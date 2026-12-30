"""Tests & Demos 1-5, 7 for Extension 06: Recurring Hotspots, Blast Radius & Root-Cause Graph."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlmodel import Session, select

from app.config import Settings
from app.core import hotspots_ext06 as hs
from app.db.models import (
    AssetConnection,
    ClosureReport,
    DepartmentTask,
    Grievance,
    GrievanceStatus,
    InfrastructureAsset,
)
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[3]


def _setup(tmp_path):
    engine = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'ext06.db'}", hmac_secret="test-secret-ext06-long"))
    init_db(engine)
    domain = load_domain("district", ROOT)
    return engine, domain


def _g(gid: str, domain, cat="C003", dept="D002", taluka="Loha", loc="Station Road",
       lat=19.1500, lon=77.3000, priority="HIGH", at=None, status=GrievanceStatus.ASSIGNED):
    return Grievance(
        id=gid, domain=domain.name, category_id=cat, department_id=dept, officer_id=f"{dept}-O1",
        description=f"Issue {gid}", description_redacted=f"Issue {gid}", language="en",
        taluka=taluka, locality=loc, lat=lat, lon=lon, priority=priority, status=status,
        submitted_at=at or datetime(2026, 1, 10, 10, 0, tzinfo=timezone.utc),
        due_at=(at or datetime(2026, 1, 10, 10, 0, tzinfo=timezone.utc)) + timedelta(days=3),
    )


def test_demo1_four_reports_one_incident_zero_recurrence(tmp_path):
    engine, domain = _setup(tmp_path)
    base = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)
    with Session(engine) as s:
        for i in range(4):
            s.add(_g(f"NS-D1-{i}", domain, at=base + timedelta(hours=i * 6), lat=19.1500 + i * 0.0002))
        s.commit()

        spots = hs.analyze_hotspots(s, domain, now=base + timedelta(days=2))
        assert len(spots) == 1
        h = spots[0]
        assert h["report_count"] == 4
        assert h["distinct_incident_count"] == 1
        assert h["recurrence_count"] == 0
        assert len(h["grievance_ids"]) == 4  # all original IDs preserved
        assert h["classification"] != "recurring"
    engine.dispose()


def test_demo2_demo4_demo5_recurrence_graph_and_inspection(tmp_path):
    engine, domain = _setup(tmp_path)
    jan = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)
    apr = datetime(2026, 4, 18, 9, 0, tzinfo=timezone.utc)
    jul = datetime(2026, 7, 12, 9, 0, tzinfo=timezone.utc)

    with Session(engine) as s:
        s.add(_g("NS-JAN", domain, at=jan, status=GrievanceStatus.CLOSED))
        s.add(ClosureReport(grievance_id="NS-JAN", officer_id="D002-O1", action_text="Patched pipe", created_at=jan + timedelta(days=5)))
        s.add(_g("NS-APR", domain, at=apr, status=GrievanceStatus.CLOSED))
        s.add(ClosureReport(grievance_id="NS-APR", officer_id="D002-O1", action_text="Replaced seal", created_at=apr + timedelta(days=2)))
        s.add(_g("NS-JUL", domain, at=jul, status=GrievanceStatus.ASSIGNED))
        s.commit()

        spots = hs.analyze_hotspots(s, domain, now=jul + timedelta(days=2))
        assert len(spots) == 1
        h = spots[0]
        assert h["distinct_incident_count"] == 3
        assert h["recurrence_count"] == 2
        assert h["post_repair_recurrences"] == 2
        assert h["classification"] == "recurring"
        assert h["avg_interval_days"] is not None and h["avg_interval_days"] > 80

        # DEMO 4: Dependency Graph & traceable root-cause hypothesis
        graph = hs.build_dependency_graph(s, domain, h)
        assert any(n["kind"] == "repair" for n in graph["nodes"])
        assert any(n["kind"] == "incident" for n in graph["nodes"])
        assert any(n["kind"] == "root_cause" for n in graph["nodes"])
        assert len(graph["hypotheses"]) == 1
        hyp = graph["hypotheses"][0]
        assert set(hyp["supporting_grievance_ids"]) == {"NS-JAN", "NS-APR", "NS-JUL"}
        assert len(hyp["alternative_explanations"]) >= 2

        # DEMO 5: Preventive inspection recommendation -> officer approves -> Extension 03 DepartmentTask
        rec = hs.ensure_inspection_recommendation(s, domain, h, hyp)
        s.commit()
        assert rec.status == "pending"
        decided = hs.decide_inspection(s, domain, rec.id, "approve", "D002-O1", "Approved pipeline check", now=jul + timedelta(days=3))
        s.commit()
        assert decided.status == "approved"
        assert decided.task_id is not None
        task = s.get(DepartmentTask, decided.task_id)
        assert task is not None and task.kind == "preventive_inspection"
    engine.dispose()


def test_demo3_blast_radius_formula_and_connectivity_honesty(tmp_path):
    engine, domain = _setup(tmp_path)
    now = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    with Session(engine) as s:
        anchor = _g("NS-ANC", domain, cat="C003", dept="D002", priority="HIGH", lat=19.1500, lon=77.3000, at=now)
        near_conn = _g("NS-CON", domain, cat="C001", dept="D001", priority="MEDIUM", lat=19.1520, lon=77.3000, at=now)
        near_unconn = _g("NS-UNC", domain, cat="C009", dept="D005", priority="LOW", lat=19.1560, lon=77.3000, at=now)
        far_away = _g("NS-FAR", domain, cat="C003", dept="D002", priority="HIGH", lat=19.2500, lon=77.4500, at=now)
        s.add_all([anchor, near_conn, near_unconn, far_away])

        s.add_all([
            InfrastructureAsset(id="P-01", domain=domain.name, kind="water_pipeline", name="Main Pipe", taluka="Loha", lat=19.1500, lon=77.3000),
            InfrastructureAsset(id="R-01", domain=domain.name, kind="road", name="Station Road", taluka="Loha", lat=19.1520, lon=77.3000),
            AssetConnection(from_asset_id="P-01", to_asset_id="R-01", relation="RUNS_UNDER", verified=True),
        ])
        s.commit()

        all_g = list(s.exec(select(Grievance)))
        assets = list(s.exec(select(InfrastructureAsset)))
        conns = list(s.exec(select(AssetConnection)))
        br = hs.compute_blast_radius(s, domain, anchor, all_g, assets, conns, now=now)

        # R = 0.5 + 0.25 * (3 - 1) = 1.0 km
        assert br["radius_km"] == 1.0
        by_id = {c["grievance_id"]: c for c in br["affected_cases"]}
        assert "NS-FAR" not in by_id
        assert by_id["NS-CON"]["basis"] == "network_connected"
        assert by_id["NS-CON"]["connectivity_score"] == 100.0
        assert by_id["NS-UNC"]["basis"] == "proximity_estimate"
        assert by_id["NS-UNC"]["connectivity_score"] == 0.0
    engine.dispose()


def test_demo7_department_scoping_isolates_unrelated_departments(tmp_path):
    engine, domain = _setup(tmp_path)
    now = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    with Session(engine) as s:
        s.add(_g("NS-W1", domain, cat="C003", dept="D002", at=now))
        s.add(_g("NS-P1", domain, cat="C001", dept="D001", at=now))
        s.add(_g("NS-E1", domain, cat="C009", dept="D005", at=now))
        s.commit()

        water = hs.analyze_hotspots(s, domain, department_id="D002", now=now)
        pwd = hs.analyze_hotspots(s, domain, department_id="D001", now=now)
        elec = hs.analyze_hotspots(s, domain, department_id="D005", now=now)
        assert {h["department_id"] for h in water} == {"D002"}
        assert {h["department_id"] for h in pwd} == {"D001"}
        assert {h["department_id"] for h in elec} == {"D005"}
    engine.dispose()
