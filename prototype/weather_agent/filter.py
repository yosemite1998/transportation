from __future__ import annotations

from typing import List, Tuple

from . import config as cfg
from .models import WarningInfo, WarningStatus


class WarningFilter:
    def __init__(self, jurisdiction: dict | None = None):
        self.jurisdiction = jurisdiction or cfg.JURISDICTION
        self._all_areas: set[str] = set()
        self._highway_names = set(cfg.HIGHWAY_ROUTES)

        for city, data in self.jurisdiction.items():
            self._all_areas.add(city)
            city_short = city.removesuffix("市")
            if city_short:
                self._all_areas.add(city_short)
            for district in data.get("districts", []):
                self._all_areas.add(district)
                self._all_areas.add(f"{city}{district}")
            for town in data.get("towns", []):
                self._all_areas.add(town)
                self._all_areas.add(f"{city}{town}")

    def filter_warnings(self, warnings: List[WarningInfo]) -> Tuple[List[WarningInfo], List[WarningInfo]]:
        matched: list[WarningInfo] = []
        unmatched: list[WarningInfo] = []
        for warning in warnings:
            is_match, reason = self._check_match(warning)
            if is_match:
                warning.status = WarningStatus.FILTERED_IN.value
                warning.match_reason = reason
                matched.append(warning)
            else:
                warning.status = WarningStatus.FILTERED_OUT.value
                warning.match_reason = reason
                unmatched.append(warning)
        return matched, unmatched

    def _check_match(self, warning: WarningInfo) -> tuple[bool, str]:
        area_match = self._match_area(warning.area)
        if area_match:
            return True, f"辖区匹配: {area_match}"

        content_area = self._match_area_in_text(warning.content)
        if content_area:
            return True, f"内容提及辖区: {content_area}"

        title_area = self._match_area_in_text(warning.title)
        if title_area:
            return True, f"标题提及辖区: {title_area}"

        route_match = self._match_highway_in_text(f"{warning.title}{warning.content}")
        if route_match:
            return True, f"高速名称匹配: {route_match}"

        return False, "不在杭州高速关注范围内"

    def _match_area(self, area: str) -> str:
        if not area:
            return ""
        for known_area in self._all_areas:
            if known_area and (known_area in area or area in known_area):
                return known_area
        return ""

    def _match_area_in_text(self, text: str) -> str:
        if not text:
            return ""
        for known_area in self._all_areas:
            if known_area and known_area in text:
                return known_area
        return ""

    def _match_highway_in_text(self, text: str) -> str:
        if not text:
            return ""
        for route in self._highway_names:
            if route and route in text:
                return route
        return ""

    def get_warning_priority(self, warning: WarningInfo) -> int:
        level_scores = {"红色": 40, "橙色": 30, "黄色": 20, "蓝色": 10}
        type_scores = {
            "台风": 25,
            "暴雨": 20,
            "雷雨大风": 20,
            "大雾": 15,
            "道路结冰": 15,
            "寒冷": 10,
        }
        return level_scores.get(warning.level, 0) + type_scores.get(warning.warning_type, 0)

    def sort_by_priority(self, warnings: List[WarningInfo]) -> List[WarningInfo]:
        return sorted(warnings, key=self.get_warning_priority, reverse=True)

