"""Grievance Graph (networkx): complaint -> incident -> location -> asset -> department -> officer."""
import json
import math
from collections import defaultdict

import networkx as nx
from sqlmodel import Session, select

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import score
from app.db.models import Grievance, GrievanceStatus
from app.domain.models import DomainConfig

_ASSET_KEYWORDS = (
    "transformer", "pipeline", "road", "pothole", "drain", "hospital", "school",
    "water", "street", "light", "bus", "hostel", "mess", "wifi", "library",
)
_PRIORITY_VAL = {"LOW": 0.25, "MEDIUM": 0.5, "HIGH": 0.75, "CRITICAL": 1.0}


def _infer_asset(g: Grievance) -> str:
    if g.signals_json:
        try:
            stored = json.loads(g.signals_json)
            if isinstance(stored, dict) and stored.get("asset"):
                return str(stored["asset"])
        except ValueError:
            pass
    txt = f"{g.english_text or ''} {g.description_redacted or ''}".lower()
    place = g.locality or g.taluka
    for kw in _ASSET_KEYWORDS:
        if kw in txt:
            return f"{kw}@{place}"
    return f"general@{place}"


def build_graph(session: Session, domain: DomainConfig) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph()
    rows = session.exec(select(Grievance).where(Grievance.domain == domain.name)).all()
    for g in rows:
        G.add_node(
            g.id,
            kind="complaint",
            citizen_hmac=g.citizen_hmac or f"anon:{g.id}",
            priority=g.priority,
            status=g.status.value,
            sensitive=g.sensitive,
        )
        loc_node = f"loc:{g.taluka}/{g.locality or g.taluka}"
        G.add_node(loc_node, kind="location", taluka=g.taluka)
        G.add_edge(g.id, loc_node, rel="AT_LOCATION")

        asset = f"asset:{_infer_asset(g)}"
        G.add_node(asset, kind="asset", label=asset.split(":", 1)[1])
        G.add_edge(g.id, asset, rel="AFFECTS_ASSET")

        if g.department_id:
            dep_node = f"dept:{g.department_id}"
            G.add_node(dep_node, kind="department", department_id=g.department_id)
            G.add_edge(g.id, dep_node, rel="ROUTED_TO")
        if g.officer_id:
            off_node = f"officer:{g.officer_id}"
            G.add_node(off_node, kind="officer", officer_id=g.officer_id)
            G.add_edge(g.id, off_node, rel="ASSIGNED_TO")
        if g.incident_id:
            inc_node = f"inc:{g.incident_id}"
            G.add_node(inc_node, kind="incident", incident_id=g.incident_id)
            G.add_edge(g.id, inc_node, rel="LINKED_INCIDENT")
    return G


def root_causes(G: nx.MultiDiGraph, profiles: dict[str, Profile], tiers: Tiers) -> list[dict]:
    asset_cases: dict[str, list[str]] = defaultdict(list)
    for u, v, data in G.edges(data=True):
        if data.get("rel") == "AFFECTS_ASSET":
            asset_cases[v].append(u)

    out = []
    for asset_node, cids in sorted(asset_cases.items()):
        citizens = {G.nodes[c]["citizen_hmac"] for c in cids}
        reopens = sum(1 for c in cids if G.nodes[c]["status"] == GrievanceStatus.REOPENED.value)
        recurrence = len(cids) + reopens
        max_sev = max(_PRIORITY_VAL.get(G.nodes[c]["priority"], 0.5) for c in cids)
        depts = {
            v.split(":", 1)[1]
            for c in cids
            for _, v, d in G.out_edges(c, data=True)
            if d.get("rel") == "ROUTED_TO"
        }
        signals = {
            "affected_citizens": min(1.0, math.log1p(len(citizens)) / math.log1p(20)),
            "recurrence": min(1.0, recurrence / 10.0),
            "severity": max_sev,
            "departments_involved": min(1.0, len(depts) / 4.0),
        }
        fcaw = score("root_cause", signals, profiles, tiers)
        label = G.nodes[asset_node]["label"]
        out.append({
            "id": asset_node,
            "asset_or_location": label,
            "case_ids": sorted(cids),
            "distinct_citizens": len(citizens),
            "recurrence": recurrence,
            "severity": max_sev,
            "departments_involved": sorted(depts),
            "fcaw": fcaw.model_dump(),
        })
    out.sort(key=lambda r: (-r["fcaw"]["score"], -r["distinct_citizens"], r["id"]))
    return out


def serialize_graph(G: nx.MultiDiGraph, domain: DomainConfig, profiles: dict[str, Profile], tiers: Tiers) -> dict:
    """Presentational graph snapshot: complaint -> incident -> asset -> locality -> department.
    Never exposes complaint text or PII; sensitive complaints stay locked (RULE-6)."""
    rcs = root_causes(G, profiles, tiers)
    rc_by_id = {r["id"]: r for r in rcs}
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str, str]] = set()

    inc_citizens: dict[str, set[str]] = defaultdict(set)
    loc_citizens: dict[str, set[str]] = defaultdict(set)
    dept_citizens: dict[str, set[str]] = defaultdict(set)
    for n, d in G.nodes(data=True):
        if d.get("kind") != "complaint":
            continue
        ch = d.get("citizen_hmac") or n
        for _, v, ed in G.out_edges(n, data=True):
            rel = ed.get("rel")
            if rel == "LINKED_INCIDENT":
                inc_citizens[v].add(ch)
            elif rel == "AT_LOCATION":
                loc_citizens[v].add(ch)
            elif rel == "ROUTED_TO":
                dept_citizens[v].add(ch)

    for n, d in G.nodes(data=True):
        kind = d.get("kind")
        if kind == "complaint":
            sens = bool(d.get("sensitive"))
            nodes[n] = {
                "id": n, "kind": "complaint",
                "label": "" if sens else n,
                "priority": d.get("priority"), "status": d.get("status"),
                "sensitive": sens, "affected_citizens": 1,
            }
            inc_id = next((v for _, v, ed in G.out_edges(n, data=True) if ed.get("rel") == "LINKED_INCIDENT"), None)
            asset_id = next((v for _, v, ed in G.out_edges(n, data=True) if ed.get("rel") == "AFFECTS_ASSET"), None)
            loc_id = next((v for _, v, ed in G.out_edges(n, data=True) if ed.get("rel") == "AT_LOCATION"), None)
            dept_id = next((v for _, v, ed in G.out_edges(n, data=True) if ed.get("rel") == "ROUTED_TO"), None)
            if inc_id and asset_id:
                edges.add((n, inc_id, "LINKED_INCIDENT"))
                edges.add((inc_id, asset_id, "AFFECTS_ASSET"))
            elif asset_id:
                edges.add((n, asset_id, "AFFECTS_ASSET"))
            if asset_id and loc_id:
                edges.add((asset_id, loc_id, "IN_LOCALITY"))
            if loc_id and dept_id:
                edges.add((loc_id, dept_id, "SERVED_BY"))
            elif asset_id and dept_id:
                edges.add((asset_id, dept_id, "INVOLVES_DEPT"))
        elif kind == "incident":
            nodes[n] = {
                "id": n, "kind": "incident", "label": d.get("incident_id", n),
                "affected_citizens": len(inc_citizens[n]) or 1,
            }
        elif kind == "asset":
            rc = rc_by_id.get(n)
            nodes[n] = {
                "id": n, "kind": "asset", "label": d.get("label", n),
                "affected_citizens": rc["distinct_citizens"] if rc else 1,
                "fcaw": rc["fcaw"] if rc else None,
                "case_ids": rc["case_ids"] if rc else [],
                "departments_involved": rc["departments_involved"] if rc else [],
                "recurrence": rc["recurrence"] if rc else 1,
            }
        elif kind == "location":
            nodes[n] = {
                "id": n, "kind": "location", "label": n.split(":", 1)[1],
                "taluka": d.get("taluka"),
                "affected_citizens": len(loc_citizens[n]) or 1,
            }
        elif kind == "department":
            dep_id = d.get("department_id", "")
            dep = domain.departments.get(dep_id)
            nodes[n] = {
                "id": n, "kind": "department",
                "label": dep.department_name if dep else dep_id,
                "department_id": dep_id,
                "affected_citizens": len(dept_citizens[n]) or 1,
            }

    return {
        "nodes": list(nodes.values()),
        "edges": [{"source": u, "target": v, "rel": r} for u, v, r in sorted(edges)],
        "root_causes": rcs,
        "label": "recommendation",
    }
