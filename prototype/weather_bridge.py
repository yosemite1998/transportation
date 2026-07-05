from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, RLock, Thread
from typing import Any

from weather_agent import config as cfg
from weather_agent.collector import WeatherCollector
from weather_agent.filter import WarningFilter
from weather_agent.models import WarningInfo, WarningStatus


class WeatherBridge:
    def __init__(self) -> None:
        self.history_file = Path(__file__).resolve().parent / "data" / "weather-history.json"
        self.collector = WeatherCollector()
        self.filter = WarningFilter(jurisdiction=cfg.JURISDICTION)
        self.all_warnings: list[WarningInfo] = []
        self.matched_warnings: list[WarningInfo] = []
        self.unmatched_warnings: list[WarningInfo] = []
        self.demo_warnings: list[WarningInfo] = []
        self.collected_once = False
        self.logs: list[dict[str, str]] = []
        self.lock = RLock()
        self.auto_enabled = False
        self.auto_interval_minutes = 30
        self.next_auto_at: datetime | None = None
        self.auto_thread: Thread | None = None
        self.auto_stop = Event()
        self.history: list[dict[str, Any]] = self._load_history()

    def collect(self, trigger: str = "manual") -> dict[str, Any]:
        with self.lock:
            self.collected_once = True
            new_warnings = self.collector.collect_all(use_mock_fallback=False)
            trigger_label = "自动采集" if trigger == "auto" else "手动采集"
            self._log(f"{trigger_label}完成，新增 {len(new_warnings)} 条中央气象台预警")

            existing = {warning.id for warning in self.all_warnings}
            for warning in new_warnings:
                if warning.id not in existing:
                    self.all_warnings.append(warning)
                    existing.add(warning.id)

            matched, unmatched = self.filter.filter_warnings(self.all_warnings)
            self.matched_warnings = self.filter.sort_by_priority(self._dedupe(matched))
            self.unmatched_warnings = self._dedupe(unmatched)
            self._log(f"筛查完成，匹配杭州高速影响预警 {len(self.matched_warnings)} 条")
            payload = self.snapshot()
            self._record_history(trigger, payload, len(new_warnings))
            return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            demo_mode = not self.collected_once and not self.all_warnings
            if demo_mode:
                active_warnings = self._get_local_rainy_season_examples()
                matched, unmatched = self.filter.filter_warnings(active_warnings)
                warnings = self.filter.sort_by_priority(matched or active_warnings)
                matched_count = len(matched)
                unmatched_count = len(unmatched)
            else:
                active_warnings = self.all_warnings
                warnings = self.filter.sort_by_priority(self.matched_warnings)
                matched_count = len(self.matched_warnings)
                unmatched_count = len(self.unmatched_warnings)

            max_level = max((self._level_value(warning.level) for warning in warnings), default=0)
            rain_count = sum(1 for warning in warnings if warning.warning_type in {"暴雨", "台风", "雷雨大风"})
            trigger = min(100, 28 + rain_count * 14 + max_level * 11) if warnings else 0
            return {
                "modulePath": "prototype/weather_agent",
                "collectionMode": "本地演示态势（未触发实时采集）" if demo_mode else "中央气象台实时采集 + 本地高速辖区筛查",
                "dataPolicy": "手动或自动采集后仅使用实时接口返回结果，不再用模拟数据补齐。",
                "isDemo": demo_mode,
                "province": cfg.PROVINCE_NAME,
                "jurisdiction": cfg.JURISDICTION,
                "highways": cfg.HANGZHOU_HIGHWAYS,
                "sources": self._source_status(demo_mode),
                "stats": {
                    "total": len(active_warnings),
                    "matched": matched_count,
                    "unmatched": unmatched_count,
                    "rainfallTriggerIndex": trigger,
                    "maxLevel": self._level_name(max_level),
                },
                "automation": {
                    "enabled": self.auto_enabled,
                    "intervalMinutes": self.auto_interval_minutes,
                    "nextRunAt": self.next_auto_at.strftime("%Y-%m-%d %H:%M:%S") if self.next_auto_at else "",
                    "historyCount": len(self.history),
                },
                "warnings": [self._warning_to_dict(warning) for warning in warnings[:30]],
                "history": self.history[-30:],
                "logs": self.logs[-40:],
                "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

    def configure_auto(self, enabled: bool, interval_minutes: int | None = None) -> dict[str, Any]:
        with self.lock:
            if interval_minutes is not None:
                self.auto_interval_minutes = max(5, min(240, int(interval_minutes)))
            self.auto_enabled = bool(enabled)
            if self.auto_enabled:
                self.next_auto_at = datetime.now() + timedelta(minutes=self.auto_interval_minutes)
                self._ensure_auto_thread()
                self._log(f"自动采集已开启，间隔 {self.auto_interval_minutes} 分钟")
            else:
                self.next_auto_at = None
                self._log("自动采集已关闭")
            return self.snapshot()

    def simulate(self) -> dict[str, Any]:
        with self.lock:
            self.collected_once = True
            timestamp = datetime.now()
            self.all_warnings = [warning for warning in self.all_warnings if warning.source != "模拟气象"]
            simulated = self._generate_slope_risk_weather_examples(timestamp)
            self.all_warnings.extend(simulated)
            matched, unmatched = self.filter.filter_warnings(self.all_warnings)
            self.matched_warnings = self.filter.sort_by_priority(self._dedupe(matched))
            self.unmatched_warnings = self._dedupe(unmatched)
            self._log(f"模拟气象已生成，新增 {len(simulated)} 条暴雨/强对流预警，其中 3 条关联边坡风险点")
            payload = self.snapshot()
            self._record_history("simulate", payload, len(simulated))
            return self.snapshot()

    def _get_local_rainy_season_examples(self) -> list[WarningInfo]:
        if self.demo_warnings:
            return self.demo_warnings

        now = datetime.now()
        examples = [
            ("杭州市临安区", "暴雨", "橙色", "未来3小时局地雨强可达60毫米以上，山区道路需防范坡面径流和浅层滑坡。", "杭瑞高速"),
            ("杭州市余杭区", "雷雨大风", "黄色", "强对流云团东移，短时大风叠加降雨，涉山路段需关注落石和排水沟漫流。", "杭州绕城高速"),
            ("湖州市德清县", "暴雨", "黄色", "连续降雨导致前期土壤含水量偏高，长深高速沿线边坡建议雨后复核。", "长深高速"),
            ("嘉兴市海宁市", "大雾", "黄色", "近地层湿度较高，夜间到清晨能见度下降，杭州湾环线高速需加强诱导。", "杭州湾环线高速"),
        ]
        for index, (area, warning_type, level, content, route) in enumerate(examples, start=1):
            self.demo_warnings.append(
                WarningInfo(
                    id=f"LOCAL_{now.strftime('%Y%m%d%H%M')}_{index}",
                    source="本地汛期样例",
                    warning_type=warning_type,
                    level=level,
                    area=area,
                    title=f"{area}气象台发布{warning_type}{level}预警信号",
                    content=f"{content}{route}重点路段纳入加密巡查。",
                    collect_time=(now - timedelta(minutes=index * 9)).strftime("%Y-%m-%d %H:%M:%S"),
                    status=WarningStatus.COLLECTED.value,
                )
            )
        self._log("当前无实时缓存，已载入杭州汛期预警样例用于态势联动")
        return self.demo_warnings

    def _generate_slope_risk_weather_examples(self, now: datetime) -> list[WarningInfo]:
        scenarios = [
            {
                "area": "杭州市临安区杭瑞高速K128+450",
                "warning_type": "暴雨",
                "level": "红色",
                "route": "杭瑞高速",
                "content": "未来3小时雨量80-110毫米，短历时强降雨将直接影响杭瑞高速K128+450边坡风险点，需防范坡面径流、坡脚汇水和浅层滑坡。",
                "coord": [120.037763, 30.243022],
                "asset": "ASSET-G56-K128-450",
            },
            {
                "area": "杭州市临安区杭长高速K84+250",
                "warning_type": "暴雨",
                "level": "橙色",
                "route": "杭长高速",
                "content": "未来6小时累计降雨70-95毫米，杭长高速K84+250半填半挖路基附近需关注外侧路肩汇水和形变加速。",
                "coord": [120.107225, 30.143587],
                "asset": "ASSET-S14-K84-250",
            },
            {
                "area": "杭州市萧山区沪昆高速K153+660",
                "warning_type": "暴雨",
                "level": "橙色",
                "route": "沪昆高速",
                "content": "河网平原短时强降雨叠加涵洞排水不畅，沪昆高速K153+660路堤和路肩塌陷风险升高。",
                "coord": [120.290083, 30.094193],
                "asset": "ASSET-G60-K153-660",
            },
            {
                "area": "杭州市余杭区",
                "warning_type": "雷雨大风",
                "level": "黄色",
                "route": "杭州绕城高速",
                "content": "强对流云团东移，未来2小时短时雨强较大，杭州绕城高速涉山和互通路段需加强排水巡查。",
                "coord": [120.3, 30.42],
                "asset": "",
            },
            {
                "area": "杭州市富阳区",
                "warning_type": "暴雨",
                "level": "黄色",
                "route": "长深高速",
                "content": "山区局地降雨明显，长深高速邻近自然山体路段需防范浅表滑塌和落石。",
                "coord": [119.95, 30.05],
                "asset": "",
            },
            {
                "area": "杭州市西湖区",
                "warning_type": "暴雨",
                "level": "黄色",
                "route": "杭州绕城高速",
                "content": "未来6小时降雨40-70毫米，绕城西线和丘陵过渡区需关注边沟水位和坡面冲刷。",
                "coord": [120.13, 30.26],
                "asset": "",
            },
            {
                "area": "杭州市钱塘区",
                "warning_type": "雷雨大风",
                "level": "黄色",
                "route": "沪昆高速",
                "content": "短时雷雨大风伴随局地强降雨，钱塘区高速平原段需加强交通诱导。",
                "coord": [120.32, 30.29],
                "asset": "",
            },
            {
                "area": "杭州市萧山区浦阳",
                "warning_type": "暴雨",
                "level": "蓝色",
                "route": "沪昆高速",
                "content": "降雨云带北抬，萧山南部高速路网需关注连续降雨对排水系统的影响。",
                "coord": [120.22, 30.02],
                "asset": "",
            },
        ]
        warnings: list[WarningInfo] = []
        for index, item in enumerate(scenarios, start=1):
            warnings.append(
                WarningInfo(
                    id=f"SIM_{now.strftime('%Y%m%d%H%M%S')}_{index}",
                    source="模拟气象",
                    warning_type=item["warning_type"],
                    level=item["level"],
                    area=item["area"],
                    title=f"{item['area']}发布{item['warning_type']}{item['level']}预警信号",
                    content=f"{item['content']}{item['route']}纳入气象-边坡风险联动推演。",
                    collect_time=(now - timedelta(minutes=index * 4)).strftime("%Y-%m-%d %H:%M:%S"),
                    status=WarningStatus.COLLECTED.value,
                    form_data={
                        "mapCoord": item["coord"],
                        "linkedRiskAsset": item["asset"],
                        "scenario": "rainstorm_slope_risk_demo",
                    },
                )
            )
        return warnings

    def _source_status(self, demo_mode: bool) -> list[dict[str, Any]]:
        sources = self.collector.get_source_status()
        simulated_count = sum(1 for warning in self.all_warnings if warning.source == "模拟气象")
        if simulated_count:
            sources.append(
                {
                    "name": "模拟气象",
                    "url": "prototype/weather_bridge.py",
                    "status": "演示推演",
                    "last_collect": datetime.now().strftime("%H:%M:%S"),
                    "count": simulated_count,
                    "filtered_non_province": 0,
                }
            )
        if demo_mode:
            sources.append(
                {
                    "name": "本地汛期样例",
                    "url": "prototype/weather_bridge.py",
                    "status": "演示态势",
                    "last_collect": "-",
                    "count": len(self.demo_warnings),
                    "filtered_non_province": 0,
                }
            )
        return sources

    def _warning_to_dict(self, warning: WarningInfo) -> dict[str, Any]:
        data = warning.to_dict()
        data["priority"] = self.filter.get_warning_priority(warning)
        data["slopeRiskBoost"] = self._risk_boost(warning)
        return data

    def _risk_boost(self, warning: WarningInfo) -> int:
        base = {"蓝色": 4, "黄色": 8, "橙色": 15, "红色": 24}.get(warning.level, 6)
        type_boost = {"台风": 12, "暴雨": 14, "雷雨大风": 9, "大雾": 2, "道路结冰": 2, "寒冷": 1}.get(warning.warning_type, 3)
        return base + type_boost

    def _level_value(self, level: str) -> int:
        return {"蓝色": 1, "黄色": 2, "橙色": 3, "红色": 4}.get(level, 0)

    def _level_name(self, level: int) -> str:
        return {1: "蓝色", 2: "黄色", 3: "橙色", 4: "红色"}.get(level, "无")

    def _ensure_auto_thread(self) -> None:
        if self.auto_thread and self.auto_thread.is_alive():
            return
        self.auto_stop.clear()
        self.auto_thread = Thread(target=self._auto_loop, name="weather-auto-collector", daemon=True)
        self.auto_thread.start()

    def _auto_loop(self) -> None:
        while not self.auto_stop.wait(2):
            with self.lock:
                enabled = self.auto_enabled
                next_run = self.next_auto_at
            if not enabled:
                continue
            if next_run and datetime.now() >= next_run:
                try:
                    self.collect(trigger="auto")
                except Exception as exc:
                    self._log(f"自动采集失败：{exc}")
                    self._record_history("auto", self.snapshot(), 0, status=f"失败: {exc}")
                with self.lock:
                    if self.auto_enabled:
                        self.next_auto_at = datetime.now() + timedelta(minutes=self.auto_interval_minutes)

    def _load_history(self) -> list[dict[str, Any]]:
        if not self.history_file.exists():
            return []
        try:
            return json.loads(self.history_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

    def _save_history(self) -> None:
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        self.history_file.write_text(json.dumps(self.history[-80:], ensure_ascii=False, indent=2), encoding="utf-8")

    def _record_history(self, trigger: str, payload: dict[str, Any], new_count: int, status: str = "成功") -> None:
        stats = payload.get("stats", {})
        trigger_labels = {"auto": "自动采集", "manual": "手动采集", "simulate": "模拟气象"}
        row = {
            "id": f"WX-{datetime.now().strftime('%Y%m%d%H%M%S')}-{len(self.history) + 1}",
            "trigger": trigger,
            "triggerLabel": trigger_labels.get(trigger, trigger),
            "collectedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": status,
            "newWarnings": new_count,
            "total": stats.get("total", 0),
            "matched": stats.get("matched", 0),
            "unmatched": stats.get("unmatched", 0),
            "maxLevel": stats.get("maxLevel", "无"),
            "rainfallTriggerIndex": stats.get("rainfallTriggerIndex", 0),
            "sources": payload.get("sources", []),
        }
        self.history.append(row)
        self.history = self.history[-80:]
        self._save_history()

    def _dedupe(self, warnings: list[WarningInfo]) -> list[WarningInfo]:
        seen: set[str] = set()
        result: list[WarningInfo] = []
        for warning in warnings:
            if warning.id not in seen:
                seen.add(warning.id)
                result.append(warning)
        return result

    def _log(self, message: str) -> None:
        self.logs.append({"time": datetime.now().strftime("%H:%M:%S"), "message": message})


bridge = WeatherBridge()
