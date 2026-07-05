from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from urllib import error as urlerror
from urllib.parse import quote
from urllib import request as urlrequest

from flask import Flask, Response, abort, jsonify, request, send_from_directory
from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, URIRef

from optical_tiles import render_tile, render_view
from weather_bridge import bridge


ROOT = Path(__file__).resolve().parent
TTL_FILE = ROOT.parent / "高速公路路基边坡动态本体业务模型.ttl"
DB_FILE = ROOT.parent / "codex_created_demo.db"
DEEPSEEK_CONFIG_FILE = ROOT.parent / "deepseek_config.json"
EX = Namespace("https://ontology.example.com/highway-risk#")
SH = Namespace("http://www.w3.org/ns/shacl#")
app = Flask(__name__, static_folder=None)


@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/<path:path>")
def static_files(path: str):
    return send_from_directory(ROOT, path)


def _local_name(uri) -> str:
    text = str(uri)
    return text.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def _label(graph: Graph, uri) -> str:
    label = graph.value(uri, RDFS.label)
    if isinstance(label, Literal):
        return str(label)
    return _local_name(uri)


def _literal(graph: Graph, subject, predicate):
    value = graph.value(subject, predicate)
    return str(value) if value is not None else None


def _db_rows(sql: str, params: tuple = ()) -> list[dict]:
    if not DB_FILE.exists():
        return []
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _db_execute(sql: str, params: tuple = ()) -> None:
    if not DB_FILE.exists():
        return
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _load_static_prototype_data() -> dict:
    data_file = ROOT / "data" / "prototype-data.json"
    if not data_file.exists():
        return {"bounds": [119.720666, 29.668238, 121.270863, 30.733195], "routes": [], "rasters": []}
    with data_file.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _asset_type_label(asset_type: str | None) -> str:
    labels = {
        "SlopeUnit": "边坡单元",
        "SubgradeSection": "路基段",
        "PavementSection": "路面段",
        "CulvertDrainage": "涵洞排水设施",
        "MonitoringPoint": "监测点",
    }
    return labels.get(asset_type or "", asset_type or "高速资产")


def _cause_bucket(local_name: str, label: str) -> str:
    text = f"{local_name} {label}"
    if any(key in text for key in ["Rain", "Rainfall", "暴雨", "降雨", "入渗", "Antecedent"]):
        return "降雨触发"
    if any(key in text for key in ["Drainage", "SurfaceRunoff", "排水", "汇水", "径流"]):
        return "排水失效"
    if any(key in text for key in ["Vegetation", "扰动", "植被"]):
        return "植被/扰动"
    if any(key in text for key in ["WeakGeology", "SoftSoil", "SlopeToe", "地质", "软土", "坡脚", "冲刷"]):
        return "地质易损"
    if any(key in text for key in ["InSAR", "Settlement", "Bearing", "形变", "沉降", "承载"]):
        return "形变加速"
    return label or local_name or "其他因子"


def _recommendation_for_asset(actions: list[dict]) -> str:
    if not actions:
        return "补充现场核查并加密雨中巡检，必要时纳入下一轮养护处置。"
    primary = actions[:2]
    return "；".join(f"{item['action_type']}（{item['action_priority']}）" for item in primary)


def _prototype_data_from_database() -> dict:
    static_data = _load_static_prototype_data()
    if not DB_FILE.exists():
        return static_data

    scenario_rows = _db_rows(
        """
        SELECT scenario_id, name, description, weather_context, objective, created_at
        FROM decision_scenario
        ORDER BY created_at DESC
        LIMIT 1
        """
    )
    scenario = scenario_rows[0] if scenario_rows else None
    scenario_id = scenario["scenario_id"] if scenario else None

    assets = _db_rows(
        """
        SELECT a.asset_id, a.scenario_id, a.segment_id, a.asset_type, a.route_name, a.stake_no,
               a.longitude, a.latitude, a.soil_type, a.drainage_condition, a.slope_grade,
               a.surface_condition, a.sar_tile_id, a.current_status,
               r.risk_score, r.risk_level, r.predicted_hazard, r.main_cause, r.confidence,
               r.causal_path, r.decision_basis,
               f.rain24h_mm, f.rain72h_mm, f.rainstorm_level, f.warning_level, f.probability,
               i.los_velocity_mm_per_year, i.deformation_acceleration, i.coherence, i.sar_scene,
               s.settlement_mm, s.settlement_rate_mm_per_day, s.cumulative_90d_mm
        FROM road_asset a
        LEFT JOIN risk_assessment r ON r.asset_id = a.asset_id
        LEFT JOIN rainfall_forecast f ON f.asset_id = a.asset_id
        LEFT JOIN insar_observation i ON i.asset_id = a.asset_id
        LEFT JOIN (
          SELECT so.*
          FROM settlement_observation so
          JOIN (
            SELECT asset_id, MAX(observed_at) AS observed_at
            FROM settlement_observation
            GROUP BY asset_id
          ) latest ON latest.asset_id = so.asset_id AND latest.observed_at = so.observed_at
        ) s ON s.asset_id = a.asset_id
        WHERE (? IS NULL OR a.scenario_id = ?)
        ORDER BY r.risk_score DESC, a.asset_id
        """,
        (scenario_id, scenario_id),
    )
    action_rows = _db_rows(
        """
        SELECT asset_id, action_type, action_priority, expected_effect, cost_estimate_cny, due_time, status
        FROM maintenance_action
        ORDER BY
          CASE action_priority WHEN '一级优先' THEN 1 WHEN '二级优先' THEN 2 WHEN '三级优先' THEN 3 ELSE 4 END,
          due_time
        """
    )
    evidence_rows = _db_rows(
        """
        SELECT e.asset_id, n.local_name, n.label, n.node_type, e.evidence_value, e.evidence_text
        FROM asset_causal_evidence e
        JOIN causal_node n ON n.node_iri = e.causal_node_iri
        ORDER BY e.asset_id, e.evidence_value DESC
        """
    )
    actions_by_asset: dict[str, list[dict]] = defaultdict(list)
    for row in action_rows:
        actions_by_asset[row["asset_id"]].append(row)

    evidence_by_asset: dict[str, list[dict]] = defaultdict(list)
    for row in evidence_rows:
        evidence_by_asset[row["asset_id"]].append(row)

    slope_units = []
    for asset in assets:
        basis = {}
        if asset.get("decision_basis"):
            try:
                basis = json.loads(asset["decision_basis"])
            except json.JSONDecodeError:
                basis = {}
        cause_scores = {
            "降雨触发": 0.0,
            "排水失效": 0.0,
            "形变加速": 0.0,
            "地质易损": 0.0,
            "植被/扰动": 0.0,
        }
        causal_evidence = []
        for evidence in evidence_by_asset.get(asset["asset_id"], []):
            bucket = _cause_bucket(evidence["local_name"], evidence["label"])
            cause_scores[bucket] = max(cause_scores.get(bucket, 0), float(evidence["evidence_value"] or 0))
            causal_evidence.append({
                "node": evidence["local_name"],
                "label": evidence["label"],
                "type": evidence["node_type"],
                "score": evidence["evidence_value"],
                "text": evidence["evidence_text"],
            })

        action_items = actions_by_asset.get(asset["asset_id"], [])
        slope_units.append({
            "id": asset["asset_id"],
            "route": asset["route_name"],
            "stake": asset["stake_no"],
            "type": _asset_type_label(asset["asset_type"]),
            "assetType": asset["asset_type"],
            "position": [asset["longitude"], asset["latitude"]],
            "soil": asset["soil_type"],
            "drainage": asset["drainage_condition"],
            "slopeGrade": asset["slope_grade"],
            "surface": asset["surface_condition"],
            "sarTileId": asset["sar_tile_id"],
            "status": asset["current_status"],
            "riskScore": round(float(asset["risk_score"] or 0)),
            "riskLevel": asset["risk_level"] or "R0 正常",
            "predictedHazard": asset["predicted_hazard"] or "待研判",
            "mainCause": asset["main_cause"] or "多因子综合风险",
            "confidence": float(asset["confidence"] or 0),
            "causalPath": asset["causal_path"] or "",
            "causeScores": cause_scores,
            "causalEvidence": causal_evidence,
            "metrics": {
                "rain24h": asset["rain24h_mm"] if asset["rain24h_mm"] is not None else basis.get("rain24h_mm", 0),
                "rain72h": asset["rain72h_mm"] if asset["rain72h_mm"] is not None else basis.get("rain72h_mm", 0),
                "losVelocity": asset["los_velocity_mm_per_year"] if asset["los_velocity_mm_per_year"] is not None else basis.get("los_velocity_mm_per_year", 0),
                "acceleration": asset["deformation_acceleration"] if asset["deformation_acceleration"] is not None else basis.get("deformation_acceleration", 0),
                "coherence": asset["coherence"] or 0,
                "settlement": asset["settlement_mm"] if asset["settlement_mm"] is not None else basis.get("settlement_mm", 0),
                "settlementRate": asset["settlement_rate_mm_per_day"] if asset["settlement_rate_mm_per_day"] is not None else basis.get("settlement_rate_mm_per_day", 0),
                "cumulative90d": asset["cumulative_90d_mm"] or 0,
                "ndviDrop": 0.08 if "植被" in str(asset["surface_condition"]) else 0.03,
            },
            "warning": {
                "rainstormLevel": asset["rainstorm_level"],
                "warningLevel": asset["warning_level"],
                "probability": asset["probability"],
            },
            "actions": action_items,
            "recommendation": _recommendation_for_asset(action_items),
        })

    route_summary = []
    for route_name in sorted({item["route"] for item in slope_units}):
        route_units = [item for item in slope_units if item["route"] == route_name]
        route_summary.append({
            "name": route_name,
            "count": len(route_units),
            "maxRisk": max((item["riskScore"] for item in route_units), default=0),
            "redOrange": sum(1 for item in route_units if item["riskLevel"].startswith(("R4", "R3"))),
        })
    route_summary.sort(key=lambda item: item["maxRisk"], reverse=True)

    generated_at = scenario["created_at"][:10] if scenario and scenario.get("created_at") else static_data.get("generatedAt")
    return {
        **static_data,
        "generatedAt": generated_at,
        "sourceDirectory": str(DB_FILE.name),
        "dataNotice": "对象、因果归因、干预推演和问答均来自 SQLite 动态本体场景库；遥感底图和路线几何沿用本地杭州高速数据。",
        "scenario": scenario,
        "routeSummary": route_summary,
        "slopeUnits": slope_units,
        "dataLineage": {
            "database": str(DB_FILE.name),
            "tables": [
                "road_asset",
                "risk_assessment",
                "rainfall_forecast",
                "insar_observation",
                "settlement_observation",
                "maintenance_action",
                "asset_causal_evidence",
                "causal_node",
            ],
            "ttl": TTL_FILE.name,
        },
    }


CONCEPT_TABLE_MAP = {
    "RoadSegment": ("road_segment", None),
    "RoadAsset": ("road_asset", None),
    "PavementSection": ("road_asset", ("asset_type", "PavementSection")),
    "SubgradeSection": ("road_asset", ("asset_type", "SubgradeSection")),
    "SlopeUnit": ("road_asset", ("asset_type", "SlopeUnit")),
    "CulvertDrainage": ("road_asset", ("asset_type", "CulvertDrainage")),
    "MonitoringPoint": ("monitoring_point", None),
    "SettlementObservation": ("settlement_observation", None),
    "InSARObservation": ("insar_observation", None),
    "RainfallForecast": ("rainfall_forecast", None),
    "RiskAssessment": ("risk_assessment", None),
    "WarningEvent": ("warning_event", None),
    "MaintenanceAction": ("maintenance_action", None),
    "DisasterEvent": ("disaster_event", None),
    "CausalNode": ("causal_node", None),
    "CausalEdge": ("causal_edge", None),
    "HazardFactor": ("causal_node", ("node_type", "HazardFactor")),
    "ConditionFactor": ("causal_node", ("node_type", "ConditionFactor")),
    "ProcessFactor": ("causal_node", ("node_type", "ProcessFactor")),
    "AssetState": ("causal_node", ("node_type", "AssetState")),
    "HazardOutcome": ("causal_node", ("node_type", "HazardOutcome")),
    "Intervention": ("causal_node", ("node_type", "Intervention")),
}


def _table_columns(table_name: str) -> list[dict]:
    return _db_rows(f"PRAGMA table_info({table_name})")


def _table_samples(table_name: str, filter_pair: tuple[str, str] | None = None) -> list[dict]:
    columns = [row["name"] for row in _table_columns(table_name)]
    if not columns:
        return []
    select_cols = ", ".join(columns[:8])
    if filter_pair:
        return _db_rows(f"SELECT {select_cols} FROM {table_name} WHERE {filter_pair[0]} = ? LIMIT 5", (filter_pair[1],))
    return _db_rows(f"SELECT {select_cols} FROM {table_name} LIMIT 5")


def _table_count(table_name: str, filter_pair: tuple[str, str] | None = None) -> int:
    if filter_pair:
        rows = _db_rows(f"SELECT COUNT(*) AS count FROM {table_name} WHERE {filter_pair[0]} = ?", (filter_pair[1],))
    else:
        rows = _db_rows(f"SELECT COUNT(*) AS count FROM {table_name}")
    return rows[0]["count"] if rows else 0


def _ontology_detail_payload(iri: str) -> dict:
    graph = Graph()
    graph.parse(str(TTL_FILE), format="turtle")
    uri = URIRef(iri)
    local = _local_name(uri)
    label = _label(graph, uri)

    concept = _db_rows("SELECT * FROM ontology_concept WHERE iri = ?", (iri,))
    prop = _db_rows("SELECT * FROM ontology_property WHERE iri = ?", (iri,))
    outgoing = _db_rows(
        """
        SELECT predicate_iri, target_iri, relation_label
        FROM ontology_relation
        WHERE source_iri = ?
        LIMIT 16
        """,
        (iri,),
    )
    incoming = _db_rows(
        """
        SELECT source_iri, predicate_iri, relation_label
        FROM ontology_relation
        WHERE target_iri = ?
        LIMIT 16
        """,
        (iri,),
    )

    table_name = None
    filter_pair = None
    if concept:
        table_name, filter_pair = CONCEPT_TABLE_MAP.get(local, (None, None))
    elif prop:
        table_name = "ontology_property"
        filter_pair = ("local_name", local)
    else:
        edge = _db_rows("SELECT * FROM causal_edge WHERE edge_iri = ?", (iri,))
        if edge:
            table_name = "causal_edge"
            filter_pair = ("edge_iri", iri)
        elif local.startswith("Edge_"):
            table_name = "causal_edge"
            filter_pair = ("edge_iri", iri)
        else:
            node = _db_rows("SELECT * FROM causal_node WHERE node_iri = ?", (iri,))
            if node:
                table_name = "causal_node"
                filter_pair = ("node_iri", iri)

    table = None
    if table_name:
        table = {
            "name": table_name,
            "filter": {"column": filter_pair[0], "value": filter_pair[1]} if filter_pair else None,
            "rowCount": _table_count(table_name, filter_pair),
            "columns": _table_columns(table_name),
            "samples": _table_samples(table_name, filter_pair),
        }

    triples = []
    for _, predicate, target in list(graph.triples((uri, None, None)))[:18]:
        triples.append({
            "predicate": _label(graph, predicate),
            "predicateLocal": _local_name(predicate),
            "value": _label(graph, target) if isinstance(target, URIRef) else str(target),
            "valueLocal": _local_name(target) if isinstance(target, URIRef) else None,
        })

    return {
        "id": iri,
        "localName": local,
        "label": label,
        "kind": "concept" if concept else "property" if prop else "instance-or-relation",
        "concept": concept[0] if concept else None,
        "property": prop[0] if prop else None,
        "table": table,
        "triples": triples,
        "relations": {
            "outgoing": outgoing,
            "incoming": incoming,
        },
    }


def _load_deepseek_config() -> dict:
    default = {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com",
        "chat_completions_path": "/chat/completions",
        "model": "deepseek-v4-flash",
        "api_key": "",
        "temperature": 0.2,
        "max_tokens": 1600,
        "timeout_seconds": 45,
        "use_mock_when_key_missing": True,
    }
    if not DEEPSEEK_CONFIG_FILE.exists():
        return default
    try:
        with DEEPSEEK_CONFIG_FILE.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        return {**default, **loaded}
    except (OSError, json.JSONDecodeError):
        return default


def _decision_context_payload() -> dict:
    scenario = _db_rows(
        """
        SELECT scenario_id, name, description, weather_context, objective, created_at
        FROM decision_scenario
        ORDER BY created_at DESC
        LIMIT 1
        """
    )
    risks = _db_rows(
        """
        SELECT a.asset_id, a.asset_type, a.route_name, a.stake_no, a.longitude, a.latitude,
               a.soil_type, a.drainage_condition, a.slope_grade, a.surface_condition, a.sar_tile_id,
               r.risk_score, r.risk_level, r.predicted_hazard, r.main_cause, r.confidence,
               r.causal_path, r.decision_basis, w.warning_level, w.requires_traffic_control,
               w.warning_reason
        FROM road_asset a
        JOIN risk_assessment r ON r.asset_id = a.asset_id
        JOIN warning_event w ON w.asset_id = a.asset_id
        ORDER BY r.risk_score DESC
        """
    )
    actions = _db_rows(
        """
        SELECT action_id, asset_id, action_type, action_priority, expected_effect,
               cost_estimate_cny, due_time, status
        FROM maintenance_action
        ORDER BY
          CASE action_priority WHEN '一级优先' THEN 1 WHEN '二级优先' THEN 2 ELSE 3 END,
          due_time
        """
    )
    evidence = _db_rows(
        """
        SELECT e.asset_id, n.label AS causal_node, n.node_type, e.evidence_value, e.evidence_text
        FROM asset_causal_evidence e
        JOIN causal_node n ON n.node_iri = e.causal_node_iri
        ORDER BY e.asset_id, e.evidence_value DESC
        """
    )
    concepts = _db_rows("SELECT COUNT(*) AS count FROM ontology_concept")
    properties = _db_rows("SELECT COUNT(*) AS count FROM ontology_property")
    config = _load_deepseek_config()
    return {
        "database": str(DB_FILE.name),
        "scenario": scenario[0] if scenario else None,
        "stats": {
            "ontologyConcepts": concepts[0]["count"] if concepts else 0,
            "ontologyProperties": properties[0]["count"] if properties else 0,
            "riskAssets": len(risks),
            "maintenanceActions": len(actions),
        },
        "risks": risks,
        "actions": actions,
        "evidence": evidence,
        "llm": {
            "provider": config.get("provider", "deepseek"),
            "model": config.get("model", "deepseek-v4-flash"),
            "configured": bool(config.get("api_key")),
            "configFile": str(DEEPSEEK_CONFIG_FILE.name),
        },
    }


def _compact_decision_context(context: dict) -> dict:
    return {
        "scenario": context.get("scenario"),
        "stats": context.get("stats"),
        "top_risks": context.get("risks", [])[:5],
        "actions": context.get("actions", [])[:12],
        "evidence": context.get("evidence", [])[:20],
    }


def _local_decision_answer(question: str, context: dict) -> str:
    risks = context.get("risks", [])
    actions = context.get("actions", [])
    if not risks:
        return "数据库中还没有可用于研判的风险对象。请先执行数据库初始化脚本。"
    top = risks[0]
    top_actions = [item for item in actions if item["asset_id"] == top["asset_id"]][:3]
    traffic = "需要同步交通管控" if top["requires_traffic_control"] else "暂不需要交通管控，但要加密巡查"
    basis = json.loads(top["decision_basis"])
    action_rows = "\n".join(
        f"| {item['action_priority']} | {item['action_type']} | {item['expected_effect']} |"
        for item in top_actions
    )
    return f"""## 研判结论
当前最需要优先处置的对象是 **{top['route_name']} {top['stake_no']}**（`{top['asset_id']}`）。风险等级为 **{top['risk_level']}**，风险分 **{top['risk_score']}**，预测灾害为 **{top['predicted_hazard']}**。

## 推理链路
1. **暴雨触发**：未来 24h 降雨 {basis['rain24h_mm']} mm，72h 累计 {basis['rain72h_mm']} mm，已进入强降雨触发阈值。
2. **工程脆弱性放大**：排水状态为“{basis['drainage_condition']}”，会放大坡脚汇水和雨水入渗。
3. **形变证据确认**：InSAR LOS 速度 {basis['los_velocity_mm_per_year']} mm/a，形变加速度 {basis['deformation_acceleration']}，说明不是单一气象风险，而是已有形变趋势被暴雨放大。
4. **历史沉降延续**：累计沉降 {basis['settlement_mm']} mm，日沉降速率 {basis['settlement_rate_mm_per_day']} mm/d，支撑“持续发展”的判断。

## 因果路径
`{top['causal_path']}`

## 处置建议
| 优先级 | 动作 | 预期效果 |
| --- | --- | --- |
{action_rows or '| 二级优先 | 现场核查并补充监测 | 补齐决策证据 |'}

## 管控判断
- {traffic}
- 雨前优先完成清沟疏排和坡脚导排；雨中关注形变加速度是否继续上升；雨后复测沉降和坡面裂缝。

## 数据来源
- SQLite 场景库：`codex_created_demo.db`
- 动态本体：`高速公路路基边坡动态本体业务模型.ttl`
- 当前问题：{question}
"""


def _call_deepseek(question: str, context: dict, config: dict) -> str:
    base_url = str(config.get("base_url", "https://api.deepseek.com")).rstrip("/")
    path = str(config.get("chat_completions_path", "/chat/completions"))
    url = f"{base_url}{path}"
    system_prompt = (
        "你是高速公路路基、边坡和道路养护决策专家。"
        "你只能基于给定动态本体业务模型和SQLite场景数据回答；"
        "回答必须使用Markdown，固定包含：## 研判结论、## 推理链路、## 因果路径、## 处置建议、## 数据来源。"
        "处置建议尽量用Markdown表格，推理链路用编号列表，明确风险对象、因果依据、预警等级、建议动作和可追溯数据表。"
    )
    payload = {
        "model": config.get("model", "deepseek-v4-flash"),
        "temperature": float(config.get("temperature", 0.2)),
        "max_tokens": int(config.get("max_tokens", 1600)),
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    "动态本体与风险研判场景数据如下：\n"
                    f"{json.dumps(_compact_decision_context(context), ensure_ascii=False)}\n\n"
                    f"用户问题：{question}"
                ),
            },
        ],
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {config.get('api_key')}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    timeout = int(config.get("timeout_seconds", 45))
    try:
        with urlrequest.urlopen(req, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]
    except (KeyError, urlerror.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Deepseek 调用失败：{exc}") from exc


def _ontology_payload() -> dict:
    if not TTL_FILE.exists():
        abort(404, f"TTL file not found: {TTL_FILE}")

    graph = Graph()
    graph.parse(str(TTL_FILE), format="turtle")

    nodes: dict[str, dict] = {}
    links: list[dict] = []

    def add_node(uri, kind: str, group: str | None = None, extra: dict | None = None):
        node_id = str(uri)
        if node_id not in nodes:
            nodes[node_id] = {
                "id": node_id,
                "name": _label(graph, uri),
                "localName": _local_name(uri),
                "kind": kind,
                "group": group or kind,
            }
        if extra:
            nodes[node_id].update({key: value for key, value in extra.items() if value is not None})
        return nodes[node_id]

    def add_link(source, target, kind: str, label: str | None = None, weight: float | None = None):
        if source is None or target is None:
            return
        source_id = str(source)
        target_id = str(target)
        if source_id not in nodes or target_id not in nodes:
            return
        links.append({
            "source": source_id,
            "target": target_id,
            "kind": kind,
            "label": label or kind,
            "weight": weight,
        })

    ontology_uri = next(graph.subjects(RDF.type, OWL.Ontology), EX.HighwayRiskOntology)
    add_node(ontology_uri, "ontology", "ontology")

    classes = sorted(set(graph.subjects(RDF.type, OWL.Class)), key=lambda item: _local_name(item))
    for cls in classes:
        add_node(cls, "class", "concept")
        if cls != ontology_uri:
            add_link(ontology_uri, cls, "defines", "定义")
        for parent in graph.objects(cls, RDFS.subClassOf):
            add_node(parent, "class", "concept")
            add_link(parent, cls, "subClassOf", "上位类")

    object_props = sorted(set(graph.subjects(RDF.type, OWL.ObjectProperty)), key=lambda item: _local_name(item))
    datatype_props = sorted(set(graph.subjects(RDF.type, OWL.DatatypeProperty)), key=lambda item: _local_name(item))
    for prop in object_props:
        add_node(prop, "objectProperty", "property")
        domain = graph.value(prop, RDFS.domain)
        range_ = graph.value(prop, RDFS.range)
        if domain:
            add_node(domain, "class", "concept")
            add_link(domain, prop, "domain", "domain")
        if range_:
            add_node(range_, "class", "concept")
            add_link(prop, range_, "range", "range")
    for prop in datatype_props:
        add_node(prop, "datatypeProperty", "property")
        domain = graph.value(prop, RDFS.domain)
        if domain:
            add_node(domain, "class", "concept")
            add_link(domain, prop, "attribute", "属性")

    shapes = sorted(set(graph.subjects(RDF.type, SH.NodeShape)), key=lambda item: _local_name(item))
    for shape in shapes:
        target = graph.value(shape, SH.targetClass)
        add_node(shape, "rule", "rule", {"targetClass": _label(graph, target) if target else None})
        if target:
            add_node(target, "class", "concept")
            add_link(shape, target, "targets", "作用对象")

    causal_types = {
        EX.CausalNode,
        EX.HazardFactor,
        EX.ConditionFactor,
        EX.ProcessFactor,
        EX.AssetState,
        EX.HazardOutcome,
        EX.Intervention,
    }
    causal_nodes = set()
    for causal_type in causal_types:
        causal_nodes.update(graph.subjects(RDF.type, causal_type))
    for node in sorted(causal_nodes, key=lambda item: _local_name(item)):
        node_type = next((item for item in graph.objects(node, RDF.type) if item in causal_types), EX.CausalNode)
        add_node(node, "causalNode", _local_name(node_type), {"causalType": _label(graph, node_type)})

    causal_edges = sorted(set(graph.subjects(RDF.type, EX.CausalEdge)), key=lambda item: _local_name(item))
    edge_rows = []
    for edge in causal_edges:
        source = graph.value(edge, EX.fromNode)
        target = graph.value(edge, EX.toNode)
        weight_text = _literal(graph, edge, EX.edgeWeight)
        try:
            weight = float(weight_text) if weight_text is not None else None
        except ValueError:
            weight = None
        direction = _literal(graph, edge, EX.effectDirection)
        evidence = _literal(graph, edge, EX.evidenceSource)
        add_node(edge, "causalEdge", "edge", {"weight": weight, "effectDirection": direction, "evidenceSource": evidence})
        if source:
            add_node(source, "causalNode", "causal")
        if target:
            add_node(target, "causalNode", "causal")
        add_link(source, target, "causes", direction or "导致", weight)
        edge_rows.append({
            "id": str(edge),
            "name": _label(graph, edge),
            "source": _label(graph, source) if source else "-",
            "target": _label(graph, target) if target else "-",
            "weight": weight,
            "evidence": evidence or "-",
        })

    for source, _, target in graph.triples((None, EX.mitigates, None)):
        add_node(source, "causalNode", "Intervention")
        add_node(target, "causalNode", "causal")
        add_link(source, target, "mitigates", "抑制", -0.45)

    compact_links = []
    seen = set()
    for link in links:
        key = (link["source"], link["target"], link["kind"])
        if key in seen:
            continue
        seen.add(key)
        compact_links.append(link)

    return {
        "ttlFile": str(TTL_FILE.name),
        "tripleCount": len(graph),
        "ontology": nodes.get(str(ontology_uri)),
        "stats": {
            "classes": len(classes),
            "objectProperties": len(object_props),
            "datatypeProperties": len(datatype_props),
            "rules": len(shapes),
            "causalNodes": len(causal_nodes),
            "causalEdges": len(causal_edges),
        },
        "nodes": list(nodes.values()),
        "links": compact_links,
        "causalEdges": edge_rows,
    }


@app.get("/api/weather/snapshot")
def weather_snapshot():
    return jsonify(bridge.snapshot())


@app.post("/api/weather/collect")
def weather_collect():
    return jsonify(bridge.collect(trigger="manual"))


@app.post("/api/weather/simulate")
def weather_simulate():
    return jsonify(bridge.simulate())


@app.post("/api/weather/auto")
def weather_auto():
    payload = request.get_json(silent=True) or {}
    enabled = bool(payload.get("enabled"))
    interval = payload.get("intervalMinutes")
    try:
        interval_minutes = int(interval) if interval is not None else None
    except (TypeError, ValueError):
        abort(400, "intervalMinutes must be a number")
    return jsonify(bridge.configure_auto(enabled=enabled, interval_minutes=interval_minutes))


@app.get("/api/prototype-data")
def prototype_data():
    return jsonify(_prototype_data_from_database())


@app.get("/api/ontology/text")
def ontology_text():
    if not TTL_FILE.exists():
        abort(404)
    return Response(
        TTL_FILE.read_text(encoding="utf-8"),
        mimetype="text/turtle; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(TTL_FILE.name)}",
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/ontology/graph")
def ontology_graph():
    return jsonify(_ontology_payload())


@app.get("/api/ontology/detail")
def ontology_detail():
    node_id = request.args.get("id", "").strip()
    if not node_id:
        abort(400, "id is required")
    return jsonify(_ontology_detail_payload(node_id))


@app.get("/api/decision/context")
def decision_context():
    return jsonify(_decision_context_payload())


@app.post("/api/decision/ask")
def decision_ask():
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question", "")).strip()
    if not question:
        abort(400, "question is required")

    context = _decision_context_payload()
    config = _load_deepseek_config()
    model = config.get("model", "deepseek-v4-flash")
    mode = "deepseek"
    try:
        if config.get("api_key"):
            answer = _call_deepseek(question, context, config)
        elif config.get("use_mock_when_key_missing", True):
            mode = "local-demo"
            answer = _local_decision_answer(question, context)
        else:
            abort(503, "Deepseek API key is not configured")
    except RuntimeError as exc:
        mode = "local-fallback"
        answer = f"{exc}\n\n已切换为本地场景数据回答：\n{_local_decision_answer(question, context)}"

    used_context = json.dumps(_compact_decision_context(context), ensure_ascii=False)
    _db_execute(
        """
        INSERT INTO decision_qa_log (question, answer, model, used_context, created_at)
        VALUES (?, ?, ?, ?, datetime('now'))
        """,
        (question, answer, f"{config.get('provider', 'deepseek')}:{model}:{mode}", used_context),
    )
    return jsonify({
        "answer": answer,
        "mode": mode,
        "model": model,
        "sources": {
            "database": str(DB_FILE.name),
            "config": str(DEEPSEEK_CONFIG_FILE.name),
            "ttl": str(TTL_FILE.name),
        },
    })


@app.get("/api/optical/tile/<int:z>/<int:x>/<int:y>.jpg")
def optical_tile(z: int, x: int, y: int):
    try:
        payload = render_tile(z, x, y)
    except ValueError:
        abort(404)
    return Response(payload, mimetype="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/optical/view.jpg")
def optical_view():
    try:
        west = float(request.args["west"])
        south = float(request.args["south"])
        east = float(request.args["east"])
        north = float(request.args["north"])
        width = int(float(request.args.get("width", 1200)))
        height = int(float(request.args.get("height", 840)))
        payload = render_view(west, south, east, north, width, height)
    except (KeyError, ValueError):
        abort(400)
    return Response(payload, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5173, debug=False)
