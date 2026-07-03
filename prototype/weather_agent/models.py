from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class WarningType(Enum):
    TYPHOON = "台风"
    RAINSTORM = "暴雨"
    THUNDERSTORM_WIND = "雷雨大风"
    FOG = "大雾"
    COLD = "寒冷"
    ROAD_ICING = "道路结冰"


class WarningLevel(Enum):
    BLUE = "蓝色"
    YELLOW = "黄色"
    ORANGE = "橙色"
    RED = "红色"


class WarningStatus(Enum):
    COLLECTED = "已采集"
    FILTERED_IN = "匹配辖区"
    FILTERED_OUT = "不匹配"


@dataclass
class WarningInfo:
    id: str
    source: str
    warning_type: str
    level: str
    area: str
    title: str
    content: str
    collect_time: str
    status: str = WarningStatus.COLLECTED.value
    match_reason: str = ""
    form_data: dict = field(default_factory=dict)
    upgrade_history: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

