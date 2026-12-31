"""Grievance Graph (networkx): complaint -> incident -> location -> asset -> department -> officer."""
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
