from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import requests

from . import config as cfg
from .models import WarningInfo, WarningLevel, WarningStatus, WarningType


def fix_mojibake(text: str) -> str:
    if not text:
        return text
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text


class WeatherCollector:
    def __init__(self):
        self._collected_ids: set[str] = set()
        self._last_source_status: dict[str, dict] = {}
        self._last_filtered_non_province = 0

    def collect_all(self, use_mock_fallback: bool | None = None) -> List[WarningInfo]:
        warnings: list[WarningInfo] = []
        api_success = False
        fallback_enabled = cfg.USE_MOCK_FALLBACK if use_mock_fallback is None else use_mock_fallback
        self._last_filtered_non_province = 0

        nmc_source = next((s for s in cfg.DATA_SOURCES if s.get("type") == "api"), None)
        if nmc_source:
            try:
                nmc_warnings = self._collect_from_nmc_api(nmc_source)
                warnings.extend(nmc_warnings)
                api_success = True
                self._last_source_status[nmc_source["name"]] = {
                    "status": "正常",
                    "count": len(nmc_warnings),
                    "filtered_non_province": self._last_filtered_non_province,
                    "time": datetime.now().strftime("%H:%M:%S"),
                }
            except Exception as exc:
                self._last_source_status[nmc_source["name"]] = {
                    "status": f"失败: {exc}",
                    "count": 0,
                    "filtered_non_province": self._last_filtered_non_province,
                    "time": datetime.now().strftime("%H:%M:%S"),
                }

        if fallback_enabled and (not api_success or len(warnings) == 0):
            mock_warnings = self._generate_mock_data()
            warnings.extend(mock_warnings)
            self._last_source_status["本地模拟补充"] = {
                "status": "已启用",
                "count": len(mock_warnings),
                "filtered_non_province": 0,
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        else:
            self._last_source_status.pop("本地模拟补充", None)

        new_warnings: list[WarningInfo] = []
        for warning in warnings:
            if warning.id not in self._collected_ids:
                self._collected_ids.add(warning.id)
                new_warnings.append(warning)
        return new_warnings

    def _collect_from_nmc_api(self, source: dict) -> List[WarningInfo]:
        all_warnings: list[WarningInfo] = []
        for warning_type in cfg.WARNING_TYPES:
            try:
                params = {
                    "pageNo": 1,
                    "pageSize": cfg.NMC_API_PAGE_SIZE,
                    "signaltype": warning_type,
                    "signallevel": "",
                    "province": "",
                }
                response = requests.get(
                    source["api_url"],
                    params=params,
                    headers=cfg.NMC_REQUEST_HEADERS,
                    timeout=cfg.NMC_API_TIMEOUT,
                )
                response.raise_for_status()
                data = json.loads(response.content.decode("utf-8"))
                if data.get("code") != 0:
                    continue
                items = data.get("data", {}).get("page", {}).get("list", [])
                for item in items:
                    warning = self._parse_nmc_item(item, warning_type)
                    if warning:
                        all_warnings.append(warning)
            except (requests.RequestException, UnicodeDecodeError, json.JSONDecodeError):
                continue
        return all_warnings

    def _parse_nmc_item(self, item: dict, expected_type: str) -> Optional[WarningInfo]:
        alert_id = item.get("alertid", "")
        title = fix_mojibake(item.get("title", ""))
        issue_time = item.get("issuetime", "")
        if not alert_id or not title:
            return None

        area, warning_type, level = self._parse_warning_title(title)
        current_province = cfg.get_province_name(cfg.SELECTED_PROVINCE)
        current_province_short = current_province.replace("省", "").replace("市", "").replace("自治区", "")
        if area and current_province not in area and current_province_short not in area:
            self._last_filtered_non_province += 1
            return None

        if warning_type and warning_type not in cfg.WARNING_TYPES:
            return None
        if expected_type and not warning_type:
            warning_type = expected_type
        if not warning_type:
            return None

        content = title
        detail_url = item.get("url", "")
        if detail_url:
            detail_content = self._fetch_nmc_detail(detail_url)
            if detail_content:
                content = detail_content

        return WarningInfo(
            id=f"NMC_{alert_id}",
            source="中央气象台",
            warning_type=warning_type,
            level=level or "黄色",
            area=area or current_province,
            title=title,
            content=fix_mojibake(content),
            collect_time=issue_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            status=WarningStatus.COLLECTED.value,
        )

    def _parse_warning_title(self, title: str) -> Tuple[str, str, str]:
        area = ""
        warning_type = ""
        level = ""

        area_match = re.search(r"^(.+?)(?:气象台发布|气象台)", title)
        if area_match:
            area = area_match.group(1).strip()
        for wtype in cfg.WARNING_TYPES:
            if wtype in title:
                warning_type = wtype
                break
        for warning_level in cfg.WARNING_LEVELS:
            if warning_level in title:
                level = warning_level
                break
        return area, warning_type, level

    def _fetch_nmc_detail(self, detail_path: str) -> Optional[str]:
        if not detail_path:
            return None
        url = f"http://www.nmc.cn{detail_path}"
        try:
            response = requests.get(url, headers=cfg.NMC_REQUEST_HEADERS, timeout=cfg.NMC_API_TIMEOUT)
            response.raise_for_status()
            html_text = response.content.decode("utf-8")
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html_text, "html.parser")
            alarm_text = soup.select_one("#alarmtext")
            if alarm_text:
                text = alarm_text.get_text(strip=True)
                if text:
                    return fix_mojibake(text)
            content_div = soup.select_one(".content") or soup.select_one(".main")
            if content_div:
                text = content_div.get_text(strip=True)
                if len(text) > 20:
                    return fix_mojibake(text)
        except Exception:
            return None
        return None

    def _generate_mock_data(self) -> List[WarningInfo]:
        now = datetime.now()
        all_areas = self._jurisdiction_areas()
        warning_templates = [
            {
                "type": WarningType.TYPHOON.value,
                "levels": [WarningLevel.BLUE.value, WarningLevel.YELLOW.value],
                "title_tpl": "{area}气象台发布台风{level}预警信号",
                "content_tpl": "受热带气旋外围环流影响，预计未来24小时内{area}风力增强，{route}涉山和高架路段需关注横风。",
            },
            {
                "type": WarningType.RAINSTORM.value,
                "levels": [WarningLevel.YELLOW.value, WarningLevel.ORANGE.value, WarningLevel.RED.value],
                "title_tpl": "{area}气象台发布暴雨{level}预警信号",
                "content_tpl": "预计未来6小时内{area}降雨量将达到{amount}毫米以上，{route}沿线边坡需防范坡面径流和浅层滑移。",
            },
            {
                "type": WarningType.THUNDERSTORM_WIND.value,
                "levels": [WarningLevel.YELLOW.value, WarningLevel.ORANGE.value],
                "title_tpl": "{area}气象台发布雷雨大风{level}预警信号",
                "content_tpl": "受强对流天气影响，预计{area}未来2小时内将出现雷雨大风，{route}路段需加强巡查和交通诱导。",
            },
            {
                "type": WarningType.FOG.value,
                "levels": [WarningLevel.YELLOW.value, WarningLevel.ORANGE.value],
                "title_tpl": "{area}气象台发布大雾{level}预警信号",
                "content_tpl": "预计{area}未来12小时内将出现能见度低于{visibility}米的大雾天气，{route}需关注低能见度行车风险。",
            },
            {
                "type": WarningType.COLD.value,
                "levels": [WarningLevel.BLUE.value, WarningLevel.YELLOW.value],
                "title_tpl": "{area}气象台发布寒冷{level}预警信号",
                "content_tpl": "受冷空气影响，预计{area}未来48小时内气温下降，山区桥隧衔接段需关注低温湿滑。",
            },
            {
                "type": WarningType.ROAD_ICING.value,
                "levels": [WarningLevel.YELLOW.value, WarningLevel.ORANGE.value],
                "title_tpl": "{area}气象台发布道路结冰{level}预警信号",
                "content_tpl": "受低温雨雪天气影响，{area}部分路段可能出现结冰现象，{route}需特别关注桥面和背阴路段。",
            },
        ]

        random.seed(datetime.now().strftime("%Y%m%d%H%M"))
        warnings: list[WarningInfo] = []
        for _ in range(random.randint(3, 7)):
            template = random.choice(warning_templates)
            area = random.choice(all_areas)
            level = random.choice(template["levels"])
            route = random.choice(cfg.HIGHWAY_ROUTES)
            content = template["content_tpl"].format(
                area=area,
                route=route,
                amount=random.randint(50, 150),
                visibility=random.choice([200, 500, 1000]),
            )
            warnings.append(
                WarningInfo(
                    id=f"MOCK_{datetime.now().strftime('%Y%m%d%H%M%S')}_{random.randint(1000, 9999)}",
                    source="本地模拟补充",
                    warning_type=template["type"],
                    level=level,
                    area=area,
                    title=template["title_tpl"].format(area=area, level=level),
                    content=content,
                    collect_time=(now - timedelta(minutes=random.randint(0, 30))).strftime("%Y-%m-%d %H:%M:%S"),
                )
            )
        return warnings

    def _jurisdiction_areas(self) -> list[str]:
        areas: list[str] = []
        seen: set[str] = set()
        for highway in cfg.HANGZHOU_HIGHWAYS.values():
            for city, data in highway.get("jurisdiction", {}).items():
                districts = data.get("districts", [])
                towns = data.get("towns", [])
                if not districts and not towns and city not in seen:
                    areas.append(city)
                    seen.add(city)
                for district in districts:
                    area = f"{city}{district}"
                    if area not in seen:
                        areas.append(area)
                        seen.add(area)
                for town in towns:
                    area = f"{city}{town}"
                    if area not in seen:
                        areas.append(area)
                        seen.add(area)
        return areas or cfg.PROVINCE_CITIES

    def get_source_status(self) -> List[dict]:
        statuses: list[dict] = []
        for source in cfg.DATA_SOURCES:
            name = source["name"]
            status_info = self._last_source_status.get(name, {})
            statuses.append(
                {
                    "name": name,
                    "url": source.get("api_url") or source.get("url", ""),
                    "status": status_info.get("status", "待采集"),
                    "last_collect": status_info.get("time", "-"),
                    "count": status_info.get("count", 0),
                    "filtered_non_province": status_info.get("filtered_non_province", 0),
                }
            )
        return statuses
