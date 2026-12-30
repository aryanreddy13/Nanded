"""Extension 06: Recurring Hotspots, Incident Deduplication, Blast Radius & Root-Cause Graph.

Core guarantees:
- Pattern A (multiple citizen reports of ONE leak close in time & space) -> distinct_incident_count = 1, recurrence = 0.
- Pattern B (separate leaks days/months apart, especially after earlier repairs) -> distinct_incident_count >= 2, recurring hotspot.
- Blast Radius follows the configurable policy formula:
    R = R_min + k * (S - 1)
    P_i = 100 * max(0, 1 - d_i / R)
    B_i = w_P * P_i + w_S * S_i + w_C * C_i + w_T * T_i
- Infrastructure connectivity is NEVER invented; proximity estimates are clearly distinguished from verified connections.
- Root-cause suggestions are evidence-backed hypotheses with alternative explanations and uncertainty.
- Preventive inspections require explicit authorised officer approval before creating an Extension 03 DepartmentTask.
"""
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import networkx as nx
from sqlalchemy import update
from sqlmodel import Session, select

from app.core import tasks
from app.core.dates import aware
from app.core.models.closure import haversine_km
from app.db.models import (
    AssetConnection,
    ClosureReport,
    DepartmentTask,
    Grievance,
    GrievanceStatus,
    InfrastructureAsset,
    InspectionRecommendation,
    TaskStatus,
)
from app.domain.models import DomainConfig, HotspotConfig
from app.jobs.watchdog import open_load
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage

_SEVERITY_SCORE = {"LOW": 1.0, "MEDIUM": 2.0, "HIGH": 3.0, "CRITICAL": 4.0}
_SEVERITY_NORM = {"LOW": 25.0, "MEDIUM": 50.0, "HIGH": 75.0, "CRITICAL": 100.0}


def _utc(t: datetime | None) -> datetime:
    if t is None:
        return datetime.now(timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _dist_km(a: Grievance | InfrastructureAsset, b: Grievance | InfrastructureAsset) -> float | None:
    if a.lat is None or a.lon is None or b.lat is None or b.lon is None:
        return None
    return haversine_km(a.lat, a.lon, b.lat, b.lon)


def _same_incident(a: Grievance, b: Grievance, cfg: HotspotConfig) -> bool:
    """Pattern A check: same physical incident vs separate recurring incident."""
    if a.incident_id and b.incident_id and a.incident_id == b.incident_id:
        return True
    if a.category_id != b.category_id:
        return False
    dt_h = abs((_utc(a.submitted_at) - _utc(b.submitted_at)).total_seconds()) / 3600.0
    if dt_h > cfg.dedup_window_hours:
        return False
    d = _dist_km(a, b)
    if d is not None:
        return d <= cfg.dedup_distance_km
    # Without coordinates, match only exact locality + taluka within the dedup window
    return bool(a.taluka and a.taluka == b.taluka and (a.locality or "") == (b.locality or ""))


def cluster_incidents(grievances: list[Grievance], cfg: HotspotConfig) -> list[list[Grievance]]:
    """Group Pattern A reports of the same physical incident into clusters without modifying DB records."""
    ordered = sorted(grievances, key=lambda g: (_utc(g.submitted_at), g.id))
    clusters: list[list[Grievance]] = []
    for g in ordered:
        placed = False
        for cl in clusters:
            if any(_same_incident(g, existing, cfg) for existing in cl):
                cl.append(g)
                placed = True
                break
        if not placed:
            clusters.append([g])
    return clusters


def hotspot_id(category_id: str, taluka: str, locality: str) -> str:
    return f"HS-{category_id}-{taluka}-{locality}".replace(" ", "_")


def classify(clusters: list[list[Grievance]], repair_dates: list[datetime], cfg: HotspotConfig) -> str:
    """new | emerging | recurring | resolved, for the separate incidents of one problem in one place."""
    starts = [min(_utc(x.submitted_at) for x in cl) for cl in clusters]
    has_gap = any((b - a).total_seconds() / 86400.0 >= cfg.min_incident_gap_days for a, b in zip(starts, starts[1:]))
    after_repair = any(rd < s for s in starts for rd in repair_dates)
    if len(clusters) >= cfg.recurrence_min_incidents and (has_gap or after_repair):
        return "recurring"
    if len(clusters) >= 2:
        return "emerging"
    return "new" if any(g.status != GrievanceStatus.CLOSED for cl in clusters for g in cl) else "resolved"


def compute_blast_radius(
    session: Session,
    domain: DomainConfig,
    anchor: Grievance,
    all_grievances: list[Grievance],
    assets: list[InfrastructureAsset],
    connections: list[AssetConnection],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute configurable Blast Radius around a hotspot anchor."""
    cfg = domain.hotspots
    now = _utc(now)
    s_val = _SEVERITY_SCORE.get(anchor.priority or "MEDIUM", 2.0)
    radius_km = cfg.blast_r_min_km + cfg.blast_k * (s_val - 1.0)

    # Build explicit connectivity adjacency (never invent connections)
    adj: dict[str, set[str]] = defaultdict(set)
    for c in connections:
        adj[c.from_asset_id].add(c.to_asset_id)
        adj[c.to_asset_id].add(c.from_asset_id)

    anchor_assets = [
        a.id for a in assets
        if anchor.lat is not None and anchor.lon is not None and a.lat is not None and a.lon is not None
        and haversine_km(anchor.lat, anchor.lon, a.lat, a.lon) <= cfg.dedup_distance_km
    ]
    connected_set: set[str] = set()
    for aid in anchor_assets:
        connected_set.update(adj.get(aid, set()))

    affected_cases: list[dict] = []
    for g in all_grievances:
        if g.id == anchor.id or g.sensitive:
            continue
        d = _dist_km(anchor, g)
        if d is None or d > radius_km:
            continue
        p_i = 100.0 * max(0.0, 1.0 - (d / radius_km))
        s_i = _SEVERITY_NORM.get(g.priority or "MEDIUM", 50.0)
        days_diff = abs((_utc(anchor.submitted_at) - _utc(g.submitted_at)).total_seconds()) / 86400.0
        t_i = 100.0 * max(0.0, 1.0 - (days_diff / max(1, cfg.recurrence_window_days)))
        # Connectivity is 100 only if a verified explicit asset link exists; else 0 (proximity estimate only)
        has_link = any(
            a.id in connected_set and a.lat is not None and a.lon is not None
            and g.lat is not None and g.lon is not None
            and haversine_km(a.lat, a.lon, g.lat, g.lon) <= cfg.dedup_distance_km
            for a in assets
        )
        c_i = 100.0 if has_link else 0.0
        b_i = (
            cfg.w_proximity * p_i
            + cfg.w_severity * s_i
            + cfg.w_connectivity * c_i
            + cfg.w_temporal * t_i
        )
        affected_cases.append({
            "grievance_id": g.id,
            "category_id": g.category_id,
            "department_id": g.department_id,
            "distance_km": round(d, 3),
            "proximity_score": round(p_i, 2),
            "severity_score": round(s_i, 2),
            "connectivity_score": round(c_i, 2),
            "temporal_score": round(t_i, 2),
            "blast_score": round(b_i, 2),
            "basis": "network_connected" if has_link else "proximity_estimate",
            "reason": (
                f"within {d:.2f} km of {radius_km:.2f} km radius"
                + (" and linked via configured infrastructure asset" if has_link else " (geographic proximity estimate only; no verified asset link)")
            ),
        })

    affected_assets = []
    for a in assets:
        d = _dist_km(anchor, a)
        if d is None:
            continue
        is_conn = a.id in anchor_assets or a.id in connected_set
        if d <= radius_km or is_conn:
            affected_assets.append({
                "asset_id": a.id,
                "name": a.name,
                "kind": a.kind,
                "distance_km": round(d, 3),
                "connected": is_conn,
                "basis": "network_connected" if is_conn else "proximity_estimate",
            })

    affected_cases.sort(key=lambda x: (-x["blast_score"], x["distance_km"]))
    return {
        "anchor_grievance_id": anchor.id,
        "radius_km": round(radius_km, 3),
        "formula": {
            "r_min_km": cfg.blast_r_min_km,
            "k": cfg.blast_k,
            "severity_s": s_val,
            "weights": {
                "proximity": cfg.w_proximity,
                "severity": cfg.w_severity,
                "connectivity": cfg.w_connectivity,
                "temporal": cfg.w_temporal,
            },
        },
        "affected_cases": affected_cases,
        "affected_assets": affected_assets,
        "missing_connectivity_data": not bool(connections),
        "label": "recommendation",
    }


def analyze_hotspots(
    session: Session,
    domain: DomainConfig,
    *,
    department_id: str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Detect distinct incidents vs genuine recurring hotspots per (category, locality/taluka)."""
    now = _utc(now)
    cfg = domain.hotspots
    since = now - timedelta(days=cfg.recurrence_window_days)

    q = select(Grievance).where(Grievance.domain == domain.name, Grievance.sensitive.is_(False), Grievance.identity_hiding.is_(False),
                                Grievance.category_id.is_not(None))
    all_rows = [g for g in session.exec(q).all() if _utc(g.submitted_at) >= since]
    assets = list(session.exec(select(InfrastructureAsset).where(InfrastructureAsset.domain == domain.name)))
    connections = list(session.exec(select(AssetConnection)))
    repairs_by_gid: dict[str, list[ClosureReport]] = defaultdict(list)
    for r in session.exec(select(ClosureReport).order_by(ClosureReport.created_at)):
        repairs_by_gid[r.grievance_id].append(r)

    groups: dict[tuple[str, str, str], list[Grievance]] = defaultdict(list)
    for g in all_rows:
        if department_id and g.department_id != department_id:
            continue
        key = (g.category_id or "UNCATEGORISED", g.taluka or "UNKNOWN", g.locality or g.taluka or "UNKNOWN")
        groups[key].append(g)

    hotspots: list[dict[str, Any]] = []
    for (cat_id, taluka, locality), rows in sorted(groups.items()):
        clusters = cluster_incidents(rows, cfg)
        distinct_count = len(clusters)
        report_count = len(rows)

        # Compute incident timestamps, gaps, and post-repair recurrences
        cluster_starts = [min(_utc(x.submitted_at) for x in cl) for cl in clusters]
        gaps_days = [
            round((cluster_starts[i] - cluster_starts[i - 1]).total_seconds() / 86400.0, 1)
            for i in range(1, len(cluster_starts))
        ]
        repair_dates = sorted(
            _utc(r.created_at)
            for g in rows
            for r in repairs_by_gid.get(g.id, [])
        )
        post_repair = sum(
            1 for cs in cluster_starts
            if any(rd < cs for rd in repair_dates)
        )
        recurrence_count = max(0, distinct_count - 1)
        unresolved = sum(1 for cl in clusters if any(g.status != GrievanceStatus.CLOSED for g in cl))

        classification = classify(clusters, repair_dates, cfg)

        anchor = sorted(rows, key=lambda x: (_SEVERITY_SCORE.get(x.priority or "LOW", 1.0), _utc(x.submitted_at)), reverse=True)[0]
        blast = compute_blast_radius(session, domain, anchor, all_rows, assets, connections, now=now)
        hid = hotspot_id(cat_id, taluka, locality)

        hotspots.append({
            "hotspot_id": hid,
            "category_id": cat_id,
            "department_id": anchor.department_id,
            "taluka": taluka,
            "locality": locality,
            "lat": None if anchor.anonymous else anchor.lat,  # app/core/anonymity.py
            "lon": None if anchor.anonymous else anchor.lon,
            "classification": classification,
            "report_count": report_count,
            "distinct_incident_count": distinct_count,
            "recurrence_count": recurrence_count,
            "post_repair_recurrences": post_repair,
            "previous_repairs": len(repair_dates),
            "interval_days": gaps_days,
            "avg_interval_days": round(sum(gaps_days) / len(gaps_days), 1) if gaps_days else None,
            "time_since_last_repair_days": round((now - repair_dates[-1]).total_seconds() / 86400.0, 1) if repair_dates else None,
            "unresolved_incidents": unresolved,
            "grievance_ids": sorted(g.id for g in rows),
            "incident_clusters": [
                {
                    "cluster_id": f"{hid}-I{idx + 1}",
                    "grievance_ids": [x.id for x in cl],
                    "report_count": len(cl),
                    "first_reported_at": min(_utc(x.submitted_at) for x in cl).isoformat(),
                }
                for idx, cl in enumerate(clusters)
            ],
            "blast_radius_km": blast["radius_km"],
            "blast_radius": blast,
            "policy_version": domain.policy_version,
            "label": "recommendation",
        })

    hotspots.sort(key=lambda h: (h["classification"] != "recurring", -h["distinct_incident_count"], -h["report_count"]))
    return hotspots


def build_dependency_graph(
    session: Session,
    domain: DomainConfig,
    hotspot: dict[str, Any],
) -> dict[str, Any]:
    """Build an evidence-backed NetworkX dependency graph and rule-based root-cause hypothesis."""
    G = nx.MultiDiGraph()
    gids = set(hotspot["grievance_ids"])
    rows = [g for g in session.exec(select(Grievance).where(Grievance.id.in_(gids))).all()]
    assets = list(session.exec(select(InfrastructureAsset).where(InfrastructureAsset.domain == domain.name)))
    connections = list(session.exec(select(AssetConnection)))

    for cl in hotspot["incident_clusters"]:
        cid = cl["cluster_id"]
        G.add_node(cid, kind="incident", report_count=cl["report_count"], first_reported_at=cl["first_reported_at"])
        for gid in cl["grievance_ids"]:
            G.add_node(gid, kind="complaint")
            G.add_edge(gid, cid, rel="IN_INCIDENT", source="clustering", explanation="grouped by temporal/spatial deduplication")

    loc_id = f"loc:{hotspot['taluka']}/{hotspot['locality']}"
    G.add_node(loc_id, kind="location", taluka=hotspot["taluka"], locality=hotspot["locality"])

    repair_ids: list[str] = []
    for g in rows:
        G.add_edge(g.id, loc_id, rel="AT_LOCATION", source="grievance", explanation="reported location")
        if g.department_id:
            dn = f"dept:{g.department_id}"
            G.add_node(dn, kind="department", department_id=g.department_id)
            G.add_edge(g.id, dn, rel="HANDLED_BY", source="routing", explanation="assigned department")
        for rep in session.exec(select(ClosureReport).where(ClosureReport.grievance_id == g.id)).all():
            rn = f"repair:{rep.id}"
            repair_ids.append(rn)
            G.add_node(rn, kind="repair", grievance_id=g.id, at=rep.created_at.isoformat())
            G.add_edge(g.id, rn, rel="REPAIRED_BY", source="closure_report", explanation=rep.action_text[:120])

    linked_assets = hotspot["blast_radius"]["affected_assets"]
    for la in linked_assets:
        an = f"asset:{la['asset_id']}"
        G.add_node(an, kind="asset", name=la["name"], asset_kind=la["kind"])
        G.add_edge(loc_id, an, rel="AFFECTS_ASSET", source=la["basis"], explanation=f"{la['distance_km']} km ({la['basis']})")
    for c in connections:
        if G.has_node(f"asset:{c.from_asset_id}") and G.has_node(f"asset:{c.to_asset_id}"):
            G.add_edge(f"asset:{c.from_asset_id}", f"asset:{c.to_asset_id}", rel=c.relation, source=c.source, verified=c.verified)

    # Rule-based possible root-cause hypothesis (never claims certainty!)
    hypotheses = []
    if hotspot["classification"] == "recurring":
        rc_id = f"rc:{hotspot['hotspot_id']}"
        hypothesis_text = (
            f"Possible recurring underlying issue at {hotspot['locality']}, {hotspot['taluka']}: "
            f"{hotspot['distinct_incident_count']} distinct incidents recorded"
            + (f" ({hotspot['post_repair_recurrences']} after earlier repairs)" if hotspot["post_repair_recurrences"] else "")
            + ". Preventive inspection recommended before assuming root cause."
        )
        G.add_node(rc_id, kind="root_cause", label=hypothesis_text)
        for g in rows:
            G.add_edge(g.id, rc_id, rel="SUPPORTS_HYPOTHESIS", source="recurrence_rule", explanation="distinct incident in same hotspot")
        hypotheses.append({
            "id": rc_id,
            "hypothesis": hypothesis_text,
            "supporting_grievance_ids": sorted(gids),
            "repair_refs": repair_ids,
            "related_assets": [la["asset_id"] for la in linked_assets],
            "confidence_method": "rule-based recurrence count & post-repair interval (not a causal probability)",
            "missing_information": (
                ["verified underground asset connectivity graph"]
                if hotspot["blast_radius"]["missing_connectivity_data"] else []
            ),
            "alternative_explanations": [
                "Independent surface incidents at nearby locations",
                "Temporary repair quality or incomplete previous work",
                "External factors (heavy rain, traffic load, seasonal demand)",
            ],
            "label": "recommendation",
        })

    return {
        "hotspot_id": hotspot["hotspot_id"],
        "nodes": [{"id": n, **d} for n, d in G.nodes(data=True)],
        "edges": [{"from": u, "to": v, **d} for u, v, d in G.edges(data=True)],
        "hypotheses": hypotheses,
        "label": "recommendation",
    }


def ensure_inspection_recommendation(
    session: Session,
    domain: DomainConfig,
    hotspot: dict[str, Any],
    hypothesis: dict[str, Any],
) -> InspectionRecommendation:
    """Create a pending preventive inspection recommendation if one does not already exist for this hotspot."""
    existing = session.exec(
        select(InspectionRecommendation).where(
            InspectionRecommendation.domain == domain.name,
            InspectionRecommendation.hotspot_id == hotspot["hotspot_id"],
        ).order_by(InspectionRecommendation.id.desc())
    ).first()
    # Suggested again only when something new was reported since a person decided.
    if existing is not None and (existing.status in ("pending", "info_requested") or set(hotspot["grievance_ids"]) <= set(json.loads(existing.supporting_grievance_ids_json))):
        return existing
    rec = InspectionRecommendation(
        domain=domain.name,
        hotspot_id=hotspot["hotspot_id"],
        root_cause=hypothesis["hypothesis"],
        department_id=hotspot["department_id"] or (domain.coordination_department_id or ""),
        supporting_grievance_ids_json=json.dumps(hotspot["grievance_ids"]),
        suggested_scope=f"Preventive inspection around {hotspot['locality']}, {hotspot['taluka']} (radius {hotspot['blast_radius_km']} km)",
        reason=f"{hotspot['distinct_incident_count']} distinct incidents ({hotspot['post_repair_recurrences']} post-repair)",
        status="pending",
        policy_version=domain.policy_version,
    )
    session.add(rec)
    session.flush()
    return rec


def decide_inspection(
    session: Session,
    domain: DomainConfig,
    rec_id: int,
    decision: str,
    officer_id: str,
    note: str = "",
    modified_scope: str | None = None,
    *,
    now: datetime | None = None,
    record=None,
) -> InspectionRecommendation:
    """Authorised officer approves (creates Extension 03 DepartmentTask!), rejects, or requests info."""
    now = _utc(now)
    session.connection().execute(update(InspectionRecommendation).where(InspectionRecommendation.id == rec_id).values(id=rec_id))  # one decision at a time
    rec = session.get(InspectionRecommendation, rec_id, populate_existing=True)
    if rec is None:
        raise KeyError("inspection recommendation not found")
    if rec.status not in ("pending", "info_requested"):
        raise ValueError(f"recommendation already decided ({rec.status})")

    if decision == "approve":
        rows = [g for gid in json.loads(rec.supporting_grievance_ids_json or "[]") if (g := session.get(Grievance, gid))]
        # the newest case that is still open, else the newest
        newest = max(rows, key=lambda g: (g.status != GrievanceStatus.CLOSED, _utc(g.submitted_at), g.id), default=None)
        parent_gid = newest.id if newest else None
        task_id = None
        if parent_gid:
            parent = session.get(Grievance, parent_gid)
            if parent is not None:
                num = tasks.next_number(session, parent_gid)
                who = tasks.pick(domain, rec.department_id, parent.category_id, parent.taluka, open_load(session)) or officer_id
                task_id = f"{parent_gid}-T{num}"
                session.add(DepartmentTask(
                    id=task_id,
                    grievance_id=parent_gid,
                    number=num,
                    category_id=parent.category_id or next(iter(domain.categories)),
                    department_id=rec.department_id,
                    officer_id=who,
                    description=modified_scope or rec.suggested_scope,
                    mandatory=False,
                    primary=False,
                    kind=tasks.PREVENTIVE,
                    follows_case=False,
                    status=TaskStatus.READY.value,
                    created_by=officer_id,
                    created_at=now,
                    due_at=now + timedelta(days=domain.verification.inspection_days),
                ))
                Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{who}", template="task_assigned", grievance_id=parent_gid,
                                                            body=f"New preventive inspection {task_id}.", tier=(parent.priority or "MEDIUM").title()))
        rec.status = "approved"
        rec.task_id = task_id
    elif decision == "reject":
        if not note.strip():
            raise ValueError("rejection reason is required")
        rec.status = "rejected"
    elif decision == "request_more_info":
        rec.status = "info_requested"
    else:
        raise ValueError("decision must be approve, reject, or request_more_info")

    rec.decided_by = officer_id
    rec.decided_at = now
    rec.decision_note = note
    if modified_scope:
        rec.suggested_scope = modified_scope
    session.add(rec)
    session.flush()
    entry = HumanRecord(actor="HUMAN", user_id=officer_id, timestamp=datetime.now(timezone.utc), tool="preventive_inspection", record_id=rec.hotspot_id,
                        decision=f"INSPECTION_{decision.upper()}", note=f"{rec.task_id or 'no task'}: {note}"[:300])
    record(entry) if record else chain.append(session, entry)
    return rec
