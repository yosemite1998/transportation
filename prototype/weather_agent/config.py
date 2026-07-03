from __future__ import annotations

from typing import Dict, List


SELECTED_PROVINCE = "zhejiang"
PROVINCE_NAME = "浙江省"
PROVINCE_CITIES = ["杭州市", "湖州市", "嘉兴市", "绍兴市", "金华市", "宁波市"]

HANGZHOU_HIGHWAYS: Dict[str, dict] = {
    "G25": {
        "name": "长深高速",
        "code": "G25",
        "jurisdiction": {"杭州市": {"districts": [], "towns": []}, "湖州市": {"districts": [], "towns": []}},
    },
    "G56": {
        "name": "杭瑞高速",
        "code": "G56",
        "jurisdiction": {"杭州市": {"districts": ["临安区", "余杭区"], "towns": []}},
    },
    "G60": {
        "name": "沪昆高速",
        "code": "G60",
        "jurisdiction": {
            "杭州市": {"districts": ["萧山区"], "towns": []},
            "嘉兴市": {"districts": ["海宁市"], "towns": []},
            "金华市": {"districts": [], "towns": []},
        },
    },
    "G92": {
        "name": "杭州湾环线高速",
        "code": "G92",
        "jurisdiction": {
            "杭州市": {"districts": ["萧山区"], "towns": []},
            "嘉兴市": {"districts": ["海宁市"], "towns": []},
            "绍兴市": {"districts": [], "towns": []},
        },
    },
    "G2504": {
        "name": "杭州绕城高速",
        "code": "G2504",
        "jurisdiction": {"杭州市": {"districts": ["余杭区", "萧山区", "西湖区"], "towns": []}},
    },
    "S14": {
        "name": "杭长高速",
        "code": "S14",
        "jurisdiction": {"杭州市": {"districts": ["余杭区", "临安区"], "towns": []}, "湖州市": {"districts": ["德清县"], "towns": []}},
    },
    "S16": {
        "name": "杭浦高速",
        "code": "S16",
        "jurisdiction": {"杭州市": {"districts": [], "towns": []}, "嘉兴市": {"districts": ["海宁市"], "towns": []}},
    },
}

SELECTED_HIGHWAYS = list(HANGZHOU_HIGHWAYS)
WARNING_TYPES = ["台风", "暴雨", "雷雨大风", "大雾", "寒冷", "道路结冰"]
HIGH_FREQUENCY_TYPES = ["台风", "暴雨", "雷雨大风", "大雾"]
WARNING_LEVELS = ["蓝色", "黄色", "橙色", "红色"]

NMC_API_PAGE_SIZE = 50
NMC_API_TIMEOUT = 15
USE_MOCK_FALLBACK = True
NMC_REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Referer": "http://www.nmc.cn/publish/alarm.html",
}


def get_province_name(_: str = SELECTED_PROVINCE) -> str:
    return PROVINCE_NAME


def get_province_cities(_: str = SELECTED_PROVINCE) -> List[str]:
    return PROVINCE_CITIES


def get_province_highways(_: str = SELECTED_PROVINCE) -> Dict[str, dict]:
    return HANGZHOU_HIGHWAYS


def get_effective_jurisdiction() -> dict:
    jurisdiction: dict[str, dict[str, set[str]]] = {}
    for code in SELECTED_HIGHWAYS:
        highway = HANGZHOU_HIGHWAYS.get(code)
        if not highway:
            continue
        for city, areas in highway["jurisdiction"].items():
            jurisdiction.setdefault(city, {"districts": set(), "towns": set()})
            jurisdiction[city]["districts"].update(areas.get("districts", []))
            jurisdiction[city]["towns"].update(areas.get("towns", []))
    return {
        city: {
            "districts": sorted(values["districts"]),
            "towns": sorted(values["towns"]),
        }
        for city, values in sorted(jurisdiction.items())
    }


def get_selected_highway_names() -> list[str]:
    return [HANGZHOU_HIGHWAYS[code]["name"] for code in SELECTED_HIGHWAYS if code in HANGZHOU_HIGHWAYS]


def get_data_sources() -> list[dict]:
    return [
        {
            "name": "中央气象台",
            "api_url": "http://www.nmc.cn/rest/findAlarm",
            "web_url": "http://www.nmc.cn/publish/alarm.html",
            "type": "api",
            "province": PROVINCE_NAME,
        }
    ]


JURISDICTION = get_effective_jurisdiction()
HIGHWAY_ROUTES = get_selected_highway_names()
DATA_SOURCES = get_data_sources()

