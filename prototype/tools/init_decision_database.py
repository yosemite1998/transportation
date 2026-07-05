from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "codex_created_demo.db"
TTL_PATH = ROOT / "高速公路路基边坡动态本体业务模型.ttl"
EX = Namespace("https://ontology.example.com/highway-risk#")


def local_name(uri) -> str:
    text = str(uri)
    return text.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def label(graph: Graph, uri) -> str:
    value = graph.value(uri, RDFS.label)
    if isinstance(value, Literal):
        return str(value)
    return local_name(uri)


def literal(graph: Graph, subject, predicate):
    value = graph.value(subject, predicate)
    return str(value) if value is not None else None


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS ontology_concept (
      iri TEXT PRIMARY KEY,
      local_name TEXT NOT NULL,
      label TEXT NOT NULL,
      kind TEXT NOT NULL,
      parent_iri TEXT,
      source_ttl TEXT NOT NULL,
      FOREIGN KEY(parent_iri) REFERENCES ontology_concept(iri)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ontology_property (
      iri TEXT PRIMARY KEY,
      local_name TEXT NOT NULL,
      label TEXT NOT NULL,
      property_type TEXT NOT NULL,
      domain_iri TEXT,
      range_iri TEXT,
      source_ttl TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ontology_relation (
      relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
      source_iri TEXT NOT NULL,
      predicate_iri TEXT NOT NULL,
      target_iri TEXT NOT NULL,
      relation_label TEXT,
      source_ttl TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS decision_scenario (
      scenario_id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      description TEXT NOT NULL,
      weather_context TEXT NOT NULL,
      objective TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS road_segment (
      segment_id TEXT PRIMARY KEY,
      route_name TEXT NOT NULL,
      start_stake TEXT NOT NULL,
      end_stake TEXT NOT NULL,
      region TEXT NOT NULL,
      length_km REAL NOT NULL,
      terrain_type TEXT NOT NULL,
      owner_unit TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS road_asset (
      asset_id TEXT PRIMARY KEY,
      scenario_id TEXT NOT NULL,
      segment_id TEXT NOT NULL,
      asset_type TEXT NOT NULL,
      route_name TEXT NOT NULL,
      stake_no TEXT NOT NULL,
      geometry_wkt TEXT NOT NULL,
      longitude REAL NOT NULL,
      latitude REAL NOT NULL,
      soil_type TEXT NOT NULL,
      drainage_condition TEXT NOT NULL,
      slope_grade TEXT NOT NULL,
      surface_condition TEXT NOT NULL,
      sar_tile_id TEXT NOT NULL,
      current_status TEXT NOT NULL,
      FOREIGN KEY(scenario_id) REFERENCES decision_scenario(scenario_id),
      FOREIGN KEY(segment_id) REFERENCES road_segment(segment_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS monitoring_point (
      point_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      point_type TEXT NOT NULL,
      sensor_code TEXT NOT NULL,
      install_date TEXT NOT NULL,
      status TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settlement_observation (
      observation_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      observed_at TEXT NOT NULL,
      settlement_mm REAL NOT NULL,
      settlement_rate_mm_per_day REAL NOT NULL,
      cumulative_90d_mm REAL NOT NULL,
      source TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS insar_observation (
      observation_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      observed_at TEXT NOT NULL,
      los_velocity_mm_per_year REAL NOT NULL,
      deformation_acceleration REAL NOT NULL,
      coherence REAL NOT NULL,
      sar_scene TEXT NOT NULL,
      source TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rainfall_forecast (
      forecast_id TEXT PRIMARY KEY,
      scenario_id TEXT NOT NULL,
      asset_id TEXT,
      area_name TEXT NOT NULL,
      forecast_start TEXT NOT NULL,
      rain24h_mm REAL NOT NULL,
      rain72h_mm REAL NOT NULL,
      rainstorm_level TEXT NOT NULL,
      warning_level TEXT NOT NULL,
      probability REAL NOT NULL,
      source TEXT NOT NULL,
      FOREIGN KEY(scenario_id) REFERENCES decision_scenario(scenario_id),
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS risk_assessment (
      assessment_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      forecast_id TEXT NOT NULL,
      assessed_at TEXT NOT NULL,
      risk_score REAL NOT NULL,
      risk_level TEXT NOT NULL,
      predicted_hazard TEXT NOT NULL,
      main_cause TEXT NOT NULL,
      confidence REAL NOT NULL,
      causal_path TEXT NOT NULL,
      do_nothing_loss TEXT NOT NULL,
      decision_basis TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id),
      FOREIGN KEY(forecast_id) REFERENCES rainfall_forecast(forecast_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS warning_event (
      warning_id TEXT PRIMARY KEY,
      assessment_id TEXT NOT NULL,
      asset_id TEXT NOT NULL,
      warning_level TEXT NOT NULL,
      warning_reason TEXT NOT NULL,
      requires_traffic_control INTEGER NOT NULL,
      issued_at TEXT NOT NULL,
      status TEXT NOT NULL,
      FOREIGN KEY(assessment_id) REFERENCES risk_assessment(assessment_id),
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS maintenance_action (
      action_id TEXT PRIMARY KEY,
      warning_id TEXT NOT NULL,
      asset_id TEXT NOT NULL,
      action_type TEXT NOT NULL,
      action_priority TEXT NOT NULL,
      expected_effect TEXT NOT NULL,
      cost_estimate_cny REAL NOT NULL,
      due_time TEXT NOT NULL,
      status TEXT NOT NULL,
      FOREIGN KEY(warning_id) REFERENCES warning_event(warning_id),
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS disaster_event (
      event_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      occurred_at TEXT NOT NULL,
      hazard_type TEXT NOT NULL,
      severity TEXT NOT NULL,
      loss_summary TEXT NOT NULL,
      counterfactual_review TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS causal_node (
      node_iri TEXT PRIMARY KEY,
      local_name TEXT NOT NULL,
      label TEXT NOT NULL,
      node_type TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS causal_edge (
      edge_iri TEXT PRIMARY KEY,
      from_node_iri TEXT NOT NULL,
      to_node_iri TEXT NOT NULL,
      edge_weight REAL NOT NULL,
      effect_direction TEXT NOT NULL,
      evidence_source TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS asset_causal_evidence (
      evidence_id TEXT PRIMARY KEY,
      asset_id TEXT NOT NULL,
      causal_node_iri TEXT NOT NULL,
      evidence_value REAL NOT NULL,
      evidence_text TEXT NOT NULL,
      FOREIGN KEY(asset_id) REFERENCES road_asset(asset_id),
      FOREIGN KEY(causal_node_iri) REFERENCES causal_node(node_iri)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS decision_qa_log (
      qa_id INTEGER PRIMARY KEY AUTOINCREMENT,
      question TEXT NOT NULL,
      answer TEXT NOT NULL,
      model TEXT NOT NULL,
      used_context TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """,
]


TABLES_TO_CLEAR = [
    "decision_qa_log",
    "asset_causal_evidence",
    "disaster_event",
    "maintenance_action",
    "warning_event",
    "risk_assessment",
    "rainfall_forecast",
    "insar_observation",
    "settlement_observation",
    "monitoring_point",
    "road_asset",
    "road_segment",
    "decision_scenario",
    "causal_edge",
    "causal_node",
    "ontology_relation",
    "ontology_property",
    "ontology_concept",
]


def load_ontology(conn: sqlite3.Connection) -> None:
    graph = Graph()
    graph.parse(str(TTL_PATH), format="turtle")

    classes = sorted(set(graph.subjects(RDF.type, OWL.Class)), key=local_name)
    for cls in classes:
        conn.execute(
            """
            INSERT INTO ontology_concept (iri, local_name, label, kind, parent_iri, source_ttl)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (str(cls), local_name(cls), label(graph, cls), "owl:Class", None, TTL_PATH.name),
        )
    for cls in classes:
        parent = graph.value(cls, RDFS.subClassOf)
        if parent:
            conn.execute(
                "UPDATE ontology_concept SET parent_iri = ? WHERE iri = ?",
                (str(parent), str(cls)),
            )

    for property_type, rdf_type in [("owl:ObjectProperty", OWL.ObjectProperty), ("owl:DatatypeProperty", OWL.DatatypeProperty)]:
        for prop in sorted(set(graph.subjects(RDF.type, rdf_type)), key=local_name):
            domain = graph.value(prop, RDFS.domain)
            range_ = graph.value(prop, RDFS.range)
            conn.execute(
                """
                INSERT INTO ontology_property (iri, local_name, label, property_type, domain_iri, range_iri, source_ttl)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(prop),
                    local_name(prop),
                    label(graph, prop),
                    property_type,
                    str(domain) if domain else None,
                    str(range_) if range_ else None,
                    TTL_PATH.name,
                ),
            )

    for source, predicate, target in graph:
        if str(source).startswith(str(EX)) and str(target).startswith(str(EX)):
            conn.execute(
                """
                INSERT INTO ontology_relation (source_iri, predicate_iri, target_iri, relation_label, source_ttl)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(source), str(predicate), str(target), label(graph, predicate), TTL_PATH.name),
            )

    causal_types = {
        EX.CausalNode,
        EX.HazardFactor,
        EX.ConditionFactor,
        EX.ProcessFactor,
        EX.AssetState,
        EX.HazardOutcome,
        EX.Intervention,
    }
    for node_type in causal_types:
        for node in graph.subjects(RDF.type, node_type):
            conn.execute(
                """
                INSERT OR REPLACE INTO causal_node (node_iri, local_name, label, node_type)
                VALUES (?, ?, ?, ?)
                """,
                (str(node), local_name(node), label(graph, node), local_name(node_type)),
            )

    for edge in graph.subjects(RDF.type, EX.CausalEdge):
        source = graph.value(edge, EX.fromNode)
        target = graph.value(edge, EX.toNode)
        if source is None or target is None:
            continue
        conn.execute(
            """
            INSERT INTO causal_edge (edge_iri, from_node_iri, to_node_iri, edge_weight, effect_direction, evidence_source)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                str(edge),
                str(source),
                str(target),
                float(literal(graph, edge, EX.edgeWeight) or 0),
                literal(graph, edge, EX.effectDirection) or "positive",
                literal(graph, edge, EX.evidenceSource) or "动态本体",
            ),
        )


def seed_scenario(conn: sqlite3.Connection) -> None:
    tz = timezone(timedelta(hours=8))
    now = datetime(2026, 7, 2, 8, 0, tzinfo=tz)
    scenario_id = "SCN-20260702-HZ-Rainstorm"
    conn.execute(
        """
        INSERT INTO decision_scenario
        (scenario_id, name, description, weather_context, objective, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            scenario_id,
            "杭州都市圈高速暴雨-软土边坡联合风险研判",
            "梅汛期强降雨预报叠加历史沉降与InSAR形变加速，研判高速路基、路堤和边坡的滑坡、塌陷、不均匀沉降风险。",
            "未来24小时局地90-130mm，72小时累计160-230mm；西部丘陵和软土路基段发生短历时强降雨概率高。",
            "识别需要雨前处置、雨中管控和雨后复测的重点对象，并给出可执行养护动作。",
            now.isoformat(),
        ),
    )

    segments = [
        ("SEG-G56-128", "杭瑞高速", "K126+900", "K130+200", "临安区青山湖-玲珑", 3.3, "丘陵挖方边坡", "杭州西部高速养护中心"),
        ("SEG-G2504-086", "杭州绕城高速", "K84+900", "K87+600", "余杭区瓶窑", 2.7, "软土路基/互通匝道", "杭州绕城养护中心"),
        ("SEG-G60-153", "沪昆高速", "K152+600", "K154+200", "萧山区浦阳", 1.6, "填方路堤/河网平原", "杭州南部养护中心"),
        ("SEG-G25-175", "长深高速", "K174+800", "K176+100", "富阳区场口", 1.3, "丘陵自然山体邻近", "富阳养护工区"),
        ("SEG-S14-084", "杭长高速", "K83+700", "K85+100", "临安区太湖源", 1.4, "半填半挖路基", "临安养护工区"),
    ]
    conn.executemany(
        """
        INSERT INTO road_segment
        (segment_id, route_name, start_stake, end_stake, region, length_km, terrain_type, owner_unit)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        segments,
    )

    assets = [
        {
            "asset_id": "ASSET-G56-K128-450",
            "segment_id": "SEG-G56-128",
            "asset_type": "SlopeUnit",
            "route_name": "杭瑞高速",
            "stake_no": "K128+450",
            "lon": 120.037763,
            "lat": 30.243022,
            "soil": "粉质黏土/残坡积土",
            "drainage": "边沟淤堵，坡脚汇水",
            "grade": "1:0.8，坡高18m",
            "surface": "坡面局部冲沟，防护网锈蚀",
            "tile": "hangzhou7",
            "status": "雨前重点布控",
            "settlement": (36.5, 3.2, 18.6),
            "insar": (22.4, 0.68, 0.74),
            "rain": (118.0, 218.0, "大暴雨", "红色", 0.82),
            "risk": (91.0, "R4 红色", "滑坡/路基不均匀沉降", "历史沉降持续发展 + 暴雨入渗 + 排水失效", 0.88),
            "traffic": 1,
            "actions": [
                ("清沟疏排+坡脚导排", "一级优先", "降低坡脚汇水与入渗放大效应，预计风险分下降10-14", 86000),
                ("临时支护与裂缝封闭", "一级优先", "抑制坡面卸荷裂缝发展，预计降低滑坡概率", 135000),
                ("雨中半幅限速限载", "一级优先", "降低路基附加荷载和应急处置暴露风险", 26000),
            ],
            "causal": [
                ("HeavyRainfall", 0.91, "24h雨量118mm，触发暴雨入渗路径"),
                ("DrainageFailure", 0.86, "边沟淤堵且坡脚汇水"),
                ("InSARAcceleration", 0.84, "LOS速度22.4mm/a，加速度0.68"),
                ("HistoricalSettlementTrend", 0.79, "90日累计沉降18.6mm"),
            ],
        },
        {
            "asset_id": "ASSET-G2504-K86-320",
            "segment_id": "SEG-G2504-086",
            "asset_type": "SubgradeSection",
            "route_name": "杭州绕城高速",
            "stake_no": "K86+320",
            "lon": 120.196476,
            "lat": 30.384693,
            "soil": "淤泥质软土/粉砂夹层",
            "drainage": "横向排水一般，中央分隔带积水",
            "grade": "低填方路基",
            "surface": "慢车道纵向裂缝、轻微错台",
            "tile": "hangzhou2",
            "status": "雨中加密巡查",
            "settlement": (28.2, 2.4, 14.9),
            "insar": (18.6, 0.46, 0.71),
            "rain": (96.0, 176.0, "暴雨", "橙色", 0.76),
            "risk": (82.0, "R3 橙色", "路基不均匀沉降/局部塌陷", "软土压缩 + 历史沉降 + 暴雨补给", 0.81),
            "traffic": 0,
            "actions": [
                ("中央分隔带排水复核", "二级优先", "降低软土路基补给水压力", 42000),
                ("雨后路面高程复测", "二级优先", "校核错台发展与沉降速率", 18000),
            ],
            "causal": [
                ("SoftSoilCompression", 0.88, "软土压缩性高，既有沉降持续"),
                ("HistoricalSettlementTrend", 0.73, "90日累计沉降14.9mm"),
                ("SubgradeBearingLoss", 0.68, "裂缝错台提示承载力下降"),
            ],
        },
        {
            "asset_id": "ASSET-G60-K153-660",
            "segment_id": "SEG-G60-153",
            "asset_type": "PavementSection",
            "route_name": "沪昆高速",
            "stake_no": "K153+660",
            "lon": 120.290083,
            "lat": 30.094193,
            "soil": "粉质黏土夹砂，近河网",
            "drainage": "涵洞出水不畅，路肩积水",
            "grade": "填方路堤6m",
            "surface": "路肩沉陷，护坡片石松动",
            "tile": "hangzhou1",
            "status": "雨前处置",
            "settlement": (22.7, 2.0, 11.3),
            "insar": (15.2, 0.39, 0.69),
            "rain": (104.0, 190.0, "暴雨", "橙色", 0.78),
            "risk": (79.0, "R3 橙色", "路堤滑移/路肩塌陷", "排水失效 + 坡脚冲刷 + 填方路堤含水率升高", 0.77),
            "traffic": 0,
            "actions": [
                ("涵洞清淤与路肩导排", "二级优先", "降低路堤侧向渗流与坡脚冲刷", 52000),
                ("护坡松动区临时封闭", "二级优先", "避免雨中局部失稳扩大", 24000),
            ],
            "causal": [
                ("DrainageFailure", 0.82, "涵洞出水不畅，路肩积水"),
                ("SlopeToeErosion", 0.69, "近河网，坡脚冲刷风险较高"),
                ("RainfallInfiltration", 0.75, "24h雨量104mm"),
            ],
        },
        {
            "asset_id": "ASSET-G25-K175-660",
            "segment_id": "SEG-G25-175",
            "asset_type": "SlopeUnit",
            "route_name": "长深高速",
            "stake_no": "K175+660",
            "lon": 120.089724,
            "lat": 30.143236,
            "soil": "全风化泥质砂岩/残坡积土",
            "drainage": "截水沟局部破损",
            "grade": "1:1.0，坡高12m",
            "surface": "坡面植被扰动，见浅表滑塌痕迹",
            "tile": "hangzhou7",
            "status": "关注观察",
            "settlement": (12.6, 1.1, 5.8),
            "insar": (10.4, 0.24, 0.66),
            "rain": (86.0, 142.0, "暴雨", "黄色", 0.67),
            "risk": (66.0, "R2 黄色", "浅层滑塌", "软弱地质 + 植被扰动 + 降雨入渗", 0.72),
            "traffic": 0,
            "actions": [
                ("截水沟修复", "三级优先", "降低坡面径流冲刷", 30000),
                ("雨后无人机复核", "三级优先", "检查浅表滑塌范围是否扩大", 12000),
            ],
            "causal": [
                ("WeakGeology", 0.78, "全风化泥质砂岩与残坡积土"),
                ("SurfaceRunoff", 0.58, "截水沟破损导致坡面径流增强"),
            ],
        },
        {
            "asset_id": "ASSET-S14-K84-250",
            "segment_id": "SEG-S14-084",
            "asset_type": "SubgradeSection",
            "route_name": "杭长高速",
            "stake_no": "K84+250",
            "lon": 120.107225,
            "lat": 30.143587,
            "soil": "粉质黏土/碎石土",
            "drainage": "边沟排水能力不足",
            "grade": "半填半挖，高差9m",
            "surface": "外侧护栏基础轻微外倾",
            "tile": "hangzhou1",
            "status": "橙色预警跟踪",
            "settlement": (30.1, 2.7, 16.2),
            "insar": (20.1, 0.55, 0.72),
            "rain": (112.0, 205.0, "暴雨-大暴雨", "橙色", 0.8),
            "risk": (85.0, "R3 橙色", "半填半挖路基滑移", "形变加速 + 排水能力不足 + 前期累计降雨", 0.84),
            "traffic": 1,
            "actions": [
                ("外侧路肩封闭与临时限载", "一级优先", "减少附加荷载，降低滑移驱动力", 36000),
                ("加密位移监测", "二级优先", "雨中2小时一次趋势判别", 22000),
            ],
            "causal": [
                ("AntecedentRainfall", 0.86, "72h累计205mm"),
                ("InSARAcceleration", 0.81, "LOS速度20.1mm/a，加速度0.55"),
                ("DrainageFailure", 0.74, "边沟排水能力不足"),
            ],
        },
    ]

    for asset in assets:
        forecast_id = f"RF-{asset['asset_id']}"
        assessment_id = f"RA-{asset['asset_id']}"
        warning_id = f"WE-{asset['asset_id']}"
        lon = asset["lon"]
        lat = asset["lat"]
        conn.execute(
            """
            INSERT INTO road_asset
            (asset_id, scenario_id, segment_id, asset_type, route_name, stake_no, geometry_wkt, longitude, latitude,
             soil_type, drainage_condition, slope_grade, surface_condition, sar_tile_id, current_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset["asset_id"],
                scenario_id,
                asset["segment_id"],
                asset["asset_type"],
                asset["route_name"],
                asset["stake_no"],
                f"POINT({lon} {lat})",
                lon,
                lat,
                asset["soil"],
                asset["drainage"],
                asset["grade"],
                asset["surface"],
                asset["tile"],
                asset["status"],
            ),
        )
        conn.execute(
            """
            INSERT INTO monitoring_point
            (point_id, asset_id, point_type, sensor_code, install_date, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (f"MP-{asset['asset_id']}", asset["asset_id"], "InSAR+水准复核点", f"SEN-{asset['tile']}", "2025-04-18", "在线"),
        )
        settlement_mm, rate, cumulative = asset["settlement"]
        for idx, offset in enumerate([90, 60, 30, 0], start=1):
            factor = (4 - idx + 1) / 4
            conn.execute(
                """
                INSERT INTO settlement_observation
                (observation_id, asset_id, observed_at, settlement_mm, settlement_rate_mm_per_day, cumulative_90d_mm, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"SET-{asset['asset_id']}-{idx}",
                    asset["asset_id"],
                    (now - timedelta(days=offset)).isoformat(),
                    round(settlement_mm - cumulative * (factor - 0.25), 2),
                    round(rate * (0.55 + idx * 0.12), 2),
                    round(cumulative * (idx / 4), 2),
                    "水准复测/巡检台账",
                ),
            )
        velocity, acceleration, coherence = asset["insar"]
        conn.execute(
            """
            INSERT INTO insar_observation
            (observation_id, asset_id, observed_at, los_velocity_mm_per_year, deformation_acceleration, coherence, sar_scene, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"INSAR-{asset['asset_id']}-20260702",
                asset["asset_id"],
                now.isoformat(),
                velocity,
                acceleration,
                coherence,
                "Sentinel-1 IW 12-day time-series",
                "Sentinel-1 InSAR时序形变",
            ),
        )
        rain24, rain72, rain_level, warning_level, probability = asset["rain"]
        conn.execute(
            """
            INSERT INTO rainfall_forecast
            (forecast_id, scenario_id, asset_id, area_name, forecast_start, rain24h_mm, rain72h_mm,
             rainstorm_level, warning_level, probability, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                forecast_id,
                scenario_id,
                asset["asset_id"],
                asset["route_name"],
                (now + timedelta(hours=12)).isoformat(),
                rain24,
                rain72,
                rain_level,
                warning_level,
                probability,
                "本地气象采集筛查模块/预报融合",
            ),
        )
        score, level, hazard, cause, confidence = asset["risk"]
        causal_path = " -> ".join(item[0] for item in asset["causal"]) + f" -> {hazard}"
        decision_basis = json.dumps(
            {
                "settlement_mm": settlement_mm,
                "settlement_rate_mm_per_day": rate,
                "los_velocity_mm_per_year": velocity,
                "deformation_acceleration": acceleration,
                "rain24h_mm": rain24,
                "rain72h_mm": rain72,
                "drainage_condition": asset["drainage"],
            },
            ensure_ascii=False,
        )
        conn.execute(
            """
            INSERT INTO risk_assessment
            (assessment_id, asset_id, forecast_id, assessed_at, risk_score, risk_level, predicted_hazard,
             main_cause, confidence, causal_path, do_nothing_loss, decision_basis)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assessment_id,
                asset["asset_id"],
                forecast_id,
                now.isoformat(),
                score,
                level,
                hazard,
                cause,
                confidence,
                causal_path,
                "若不处置，雨中可能出现车道沉陷、边坡浅层滑塌或交通中断，预计应急抢险成本放大2-5倍。",
                decision_basis,
            ),
        )
        conn.execute(
            """
            INSERT INTO warning_event
            (warning_id, assessment_id, asset_id, warning_level, warning_reason, requires_traffic_control, issued_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                warning_id,
                assessment_id,
                asset["asset_id"],
                warning_level,
                f"{level}：{cause}，预测{hazard}",
                asset["traffic"],
                now.isoformat(),
                "已生成预案",
            ),
        )
        for action_index, action in enumerate(asset["actions"], start=1):
            conn.execute(
                """
                INSERT INTO maintenance_action
                (action_id, warning_id, asset_id, action_type, action_priority, expected_effect, cost_estimate_cny, due_time, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"ACT-{asset['asset_id']}-{action_index}",
                    warning_id,
                    asset["asset_id"],
                    action[0],
                    action[1],
                    action[2],
                    action[3],
                    (now + timedelta(hours=6 + action_index * 4)).isoformat(),
                    "待派发",
                ),
            )
        for node_name, evidence_value, evidence_text in asset["causal"]:
            conn.execute(
                """
                INSERT INTO asset_causal_evidence (evidence_id, asset_id, causal_node_iri, evidence_value, evidence_text)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    f"EVI-{asset['asset_id']}-{node_name}",
                    asset["asset_id"],
                    str(EX[node_name]),
                    evidence_value,
                    evidence_text,
                ),
            )

    conn.execute(
        """
        INSERT INTO disaster_event
        (event_id, asset_id, occurred_at, hazard_type, severity, loss_summary, counterfactual_review)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "DIS-20240623-G56-K128",
            "ASSET-G56-K128-450",
            "2024-06-23T05:20:00+08:00",
            "浅层滑塌",
            "一般",
            "边坡浅层滑塌约80m3，占用应急车道2小时。",
            "反事实复盘显示，如雨前完成清沟疏排并封闭坡顶裂缝，可将坡脚汇水证据值从0.86降至0.45，风险等级从R4降至R3。",
        ),
    )


def main() -> None:
    conn = connect()
    try:
        for statement in SCHEMA:
            conn.execute(statement)
        for table in TABLES_TO_CLEAR:
            conn.execute(f"DELETE FROM {table}")
        load_ontology(conn)
        seed_scenario(conn)
        conn.commit()

        counts = {}
        for table in [
            "ontology_concept",
            "ontology_property",
            "road_asset",
            "risk_assessment",
            "warning_event",
            "maintenance_action",
            "causal_edge",
        ]:
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(json.dumps({"db": str(DB_PATH), "counts": counts}, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
