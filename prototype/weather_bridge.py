from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from weather_agent import config as cfg
from weather_agent.collector import WeatherCollector
from weather_agent.filter import WarningFilter
from weather_agent.models import WarningInfo, WarningStatus


class WeatherBridge:
    def __init__(self) -> None:
        self.collector = WeatherCollector()
        self.filter = WarningFilter(jurisdiction=cfg.JURISDICTION)
        self.all_warnings: list[WarningInfo] = []
        self.matched_warnings: list[WarningInfo] = []
        self.unmatched_warnings: list[WarningInfo] = []
        self.demo_warnings: list[WarningInfo] = []
        self.collected_once = False
        self.logs: list[dict[str, str]] = []

    def collect(self) -> dict[str, Any]:
        self.collected_once = True
        new_warnings = self.collector.collect_all(use_mock_fallback=False)
        self._log(f"实时采集完成，新增 {len(new_warnings)} 条中央气象台预警")

        existing = {warning.id for warning in self.all_warnings}
        for warning in new_warnings:
            if warning.id not in existing:
                self.all_warnings.append(warning)
                existing.add(warning.id)

        matched, unmatched = self.filter.filter_warnings(self.all_warnings)
        self.matched_warnings = self.filter.sort_by_priority(self._dedupe(matched))
        self.unmatched_warnings = self._dedupe(unmatched)
        self._log(f"筛查完成，匹配杭州高速影响预警 {len(self.matched_warnings)} 条")
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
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
            "dataPolicy": "点击采集后仅使用实时接口返回结果，不再用模拟数据补齐。",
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
            "warnings": [self._warning_to_dict(warning) for warning in warnings[:20]],
            "logs": self.logs[-20:],
            "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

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

    def _source_status(self, demo_mode: bool) -> list[dict[str, Any]]:
        sources = self.collector.get_source_status()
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
