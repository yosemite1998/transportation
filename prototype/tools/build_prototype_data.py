from __future__ import annotations

import json
import math
import random
import struct
from pathlib import Path
from typing import Any

import rasterio
from rasterio.warp import transform_bounds


SOURCE_DIR = Path(r"C:\项目文档\智能体试验\Transportation\hz_gaosu\hz_gaosu")
OUT_DIR = Path(__file__).resolve().parents[1] / "data"
OUT_FILE = OUT_DIR / "prototype-data.json"


def read_dbf(path: Path) -> list[dict[str, str]]:
    data = path.read_bytes()
    count = struct.unpack("<I", data[4:8])[0]
    header_len = struct.unpack("<H", data[8:10])[0]
    record_len = struct.unpack("<H", data[10:12])[0]
    fields: list[tuple[str, int]] = []
    pos = 32
    while data[pos] != 0x0D:
        desc = data[pos : pos + 32]
        name = desc[:11].split(b"\x00", 1)[0].decode("ascii", "replace")
        fields.append((name, desc[16]))
        pos += 32

    rows: list[dict[str, str]] = []
    for i in range(count):
        rec = data[header_len + i * record_len : header_len + (i + 1) * record_len]
        if not rec or rec[0:1] == b"*":
            rows.append({})
            continue
        offset = 1
        row: dict[str, str] = {}
        for name, length in fields:
            raw = rec[offset : offset + length]
            offset += length
            row[name] = raw.decode("utf-8", errors="replace").strip()
        rows.append(row)
    return rows


def read_polyline_shp(path: Path) -> list[list[list[tuple[float, float]]]]:
    data = path.read_bytes()
    pos = 100
    shapes: list[list[list[tuple[float, float]]]] = []
    while pos < len(data):
        if pos + 8 > len(data):
            break
        rec_len = struct.unpack(">i", data[pos + 4 : pos + 8])[0] * 2
        pos += 8
        rec = data[pos : pos + rec_len]
        pos += rec_len
        if len(rec) < 44:
            shapes.append([])
            continue
        shape_type = struct.unpack("<i", rec[:4])[0]
        if shape_type == 0:
            shapes.append([])
            continue
        if shape_type != 3:
            raise ValueError(f"Unsupported shape type: {shape_type}")
        num_parts, num_points = struct.unpack("<2i", rec[36:44])
        parts_offset = 44
        parts = list(struct.unpack(f"<{num_parts}i", rec[parts_offset : parts_offset + 4 * num_parts]))
        points_offset = parts_offset + 4 * num_parts
        points_raw = rec[points_offset : points_offset + 16 * num_points]
        points = [
            struct.unpack("<2d", points_raw[i * 16 : i * 16 + 16])
            for i in range(num_points)
        ]
        line_parts: list[list[tuple[float, float]]] = []
        for idx, start in enumerate(parts):
            end = parts[idx + 1] if idx + 1 < len(parts) else num_points
            line_parts.append(points[start:end])
        shapes.append(line_parts)
    return shapes


def line_length(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for a, b in zip(points, points[1:]):
        dx = (b[0] - a[0]) * 96.0
        dy = (b[1] - a[1]) * 111.0
        total += math.hypot(dx, dy)
    return total


def simplify_by_stride(points: list[tuple[float, float]], max_points: int = 80) -> list[list[float]]:
    if len(points) <= max_points:
        chosen = points
    else:
        step = max(1, math.ceil(len(points) / max_points))
        chosen = points[::step]
        if chosen[-1] != points[-1]:
            chosen.append(points[-1])
    return [[round(x, 6), round(y, 6)] for x, y in chosen]


def midpoint(points: list[tuple[float, float]]) -> tuple[float, float]:
    if not points:
        return (0.0, 0.0)
    return points[len(points) // 2]


def raster_inventory() -> list[dict[str, Any]]:
    rasters: list[dict[str, Any]] = []
    for path in sorted(SOURCE_DIR.glob("hangzhou*.tif*")):
        with rasterio.open(path) as ds:
            bounds_4326 = ds.bounds
            if ds.crs and str(ds.crs) != "EPSG:4326":
                bounds_4326 = transform_bounds(ds.crs, "EPSG:4326", *ds.bounds, densify_pts=21)
            raster_type = "SAR派生栅格"
            if ds.count == 3 and ds.dtypes[0] == "uint8":
                raster_type = "RGB底图"
            rasters.append(
                {
                    "name": path.name,
                    "type": raster_type,
                    "size": [ds.width, ds.height],
                    "bands": ds.count,
                    "dtype": ds.dtypes[0],
                    "crs": str(ds.crs),
                    "resolution": [round(float(ds.res[0]), 8), round(float(abs(ds.res[1])), 8)],
                    "bounds": [round(float(x), 6) for x in bounds_4326],
                    "nodata": ds.nodata,
                }
            )
    return rasters


def risk_level(score: int) -> str:
    if score >= 88:
        return "R4 红色"
    if score >= 74:
        return "R3 橙色"
    if score >= 58:
        return "R2 黄色"
    if score >= 38:
        return "R1 关注"
    return "R0 正常"


def build() -> None:
    rows = read_dbf(SOURCE_DIR / "hangzhougaosu.dbf")
    shapes = read_polyline_shp(SOURCE_DIR / "hangzhougaosu.shp")
    features: list[dict[str, Any]] = []
    route_lengths: dict[str, float] = {}

    for i, (parts, row) in enumerate(zip(shapes, rows)):
        if not parts:
            continue
        part = max(parts, key=len)
        length_km = line_length(part)
        name = row.get("name") or "未命名高速"
        route_lengths[name] = route_lengths.get(name, 0.0) + length_km
        features.append(
            {
                "id": f"road-{i + 1:04d}",
                "name": name,
                "bridge": row.get("bridge") == "T",
                "oneway": row.get("oneway"),
                "lengthKm": round(length_km, 2),
                "points": simplify_by_stride(part),
            }
        )

    top_routes = sorted(route_lengths.items(), key=lambda item: item[1], reverse=True)[:12]
    candidate_features = [
        f for f in features if f["name"] in {name for name, _ in top_routes} and f["lengthKm"] > 0.25
    ]
    random.seed(20260627)
    selected = random.sample(candidate_features, min(42, len(candidate_features)))

    slope_units: list[dict[str, Any]] = []
    for idx, feat in enumerate(selected, start=1):
        pts = [(float(x), float(y)) for x, y in feat["points"]]
        lon, lat = midpoint(pts)
        rainfall = random.randint(45, 210)
        antecedent = random.randint(70, 330)
        deformation = round(random.uniform(1.5, 28.0), 1)
        acceleration = round(random.uniform(0.02, 1.6), 2)
        ndvi_drop = round(random.uniform(0.0, 0.42), 2)
        drainage = random.choice(["良好", "局部淤堵", "疑似堵塞", "能力不足"])
        soil = random.choice(["软土路基", "残坡积土", "强风化泥岩", "粉质黏土", "花岗岩风化壳"])
        slope_type = random.choice(["挖方边坡", "填方路堤", "半填半挖", "自然山体邻近"])
        vulnerability = random.randint(22, 88)
        score = int(
            min(
                99,
                16
                + 0.07 * rainfall
                + 0.025 * antecedent
                + 0.9 * deformation
                + 4.5 * acceleration
                + 28 * ndvi_drop
                + 0.22 * vulnerability
                + (8 if drainage in {"疑似堵塞", "能力不足"} else 3 if drainage == "局部淤堵" else 0),
            )
        )
        cause_scores = {
            "降雨触发": round(min(0.98, (rainfall / 220) * 0.52 + (antecedent / 360) * 0.28), 2),
            "形变加速": round(min(0.98, deformation / 32 * 0.55 + acceleration / 2 * 0.34), 2),
            "排水失效": round(0.82 if drainage == "疑似堵塞" else 0.64 if drainage == "能力不足" else 0.38 if drainage == "局部淤堵" else 0.18, 2),
            "地质易损": round(vulnerability / 100, 2),
            "植被/扰动": round(min(0.88, ndvi_drop * 1.8), 2),
        }
        top_cause = max(cause_scores.items(), key=lambda item: item[1])[0]
        slope_units.append(
            {
                "id": f"SU-{idx:03d}",
                "roadId": feat["id"],
                "route": feat["name"],
                "position": [round(lon, 6), round(lat, 6)],
                "stake": f"K{random.randint(3, 176)}+{random.randint(0, 980):03d}",
                "type": slope_type,
                "soil": soil,
                "drainage": drainage,
                "riskScore": score,
                "riskLevel": risk_level(score),
                "confidence": round(random.uniform(0.58, 0.91), 2),
                "mainCause": top_cause,
                "metrics": {
                    "rain24h": rainfall,
                    "rain72h": antecedent,
                    "losVelocity": deformation,
                    "acceleration": acceleration,
                    "ndviDrop": ndvi_drop,
                    "vulnerability": vulnerability,
                },
                "causeScores": cause_scores,
                "recommendation": recommendation(score, top_cause, drainage),
            }
        )

    bounds = [
        min(p[0] for f in features for p in f["points"]),
        min(p[1] for f in features for p in f["points"]),
        max(p[0] for f in features for p in f["points"]),
        max(p[1] for f in features for p in f["points"]),
    ]

    data = {
        "generatedAt": "2026-06-27",
        "sourceDirectory": str(SOURCE_DIR),
        "dataNotice": "风险单元为原型推演样例；路线和遥感元数据来自本地杭州高速数据。",
        "bounds": [round(x, 6) for x in bounds],
        "routes": features,
        "routeSummary": [
            {"name": name, "lengthKm": round(length, 2)} for name, length in top_routes
        ],
        "rasters": raster_inventory(),
        "slopeUnits": sorted(slope_units, key=lambda item: item["riskScore"], reverse=True),
        "causalGraph": {
            "nodes": [
                "持续降雨",
                "排水状态",
                "土体含水量",
                "地质易损性",
                "植被/扰动",
                "形变速度",
                "形变加速度",
                "边坡风险",
                "干预措施",
            ],
            "edges": [
                ["持续降雨", "土体含水量"],
                ["排水状态", "土体含水量"],
                ["土体含水量", "形变加速度"],
                ["地质易损性", "形变速度"],
                ["植被/扰动", "土体含水量"],
                ["形变速度", "边坡风险"],
                ["形变加速度", "边坡风险"],
                ["干预措施", "排水状态"],
                ["干预措施", "边坡风险"],
            ],
        },
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_FILE}")
    print(f"Routes: {len(features)}; slope units: {len(slope_units)}")


def recommendation(score: int, cause: str, drainage: str) -> str:
    if score >= 88:
        return "立即现场核查，必要时临时交通管控；同步清排水、布设裂缝/位移监测。"
    if score >= 74:
        if cause == "排水失效" or drainage in {"疑似堵塞", "能力不足"}:
            return "24小时内清沟疏排并复核涵洞能力；暴雨窗口加密巡检。"
        return "安排专项巡检，复核坡面裂缝、渗水和路面沉降；准备临时支护。"
    if score >= 58:
        return "纳入黄色关注清单，雨前巡检，雨后复核形变趋势。"
    if score >= 38:
        return "保持常规监测，关注连续降雨后的风险变化。"
    return "常态监测。"


if __name__ == "__main__":
    build()
