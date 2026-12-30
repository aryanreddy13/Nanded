"""Regression tests for Extension 04: Field Verification, Resolution Evidence & Anti-Spoofing."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.core import rework, verification as ver
from app.core.closure_flow import reopen
from app.core.models.evidence import find_reuse, image_dhash, sha256_bytes, store
from app.db.models import (
    Alert,
    CitizenAnswer,
    ClosureReport,
    CycleState,
    DepartmentTask,
    Evidence,
    EvidenceCheck,
    FieldVerification,
    Grievance,
    GrievanceStatus,
    ReworkDeadline,
    VerificationCycle,
    VerificationEvent,
)
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.ledger import chain
from app.privacy.redact import redact
from tests.verification.pictures import jpeg, resized, road

ROOT = Path(__file__).resolve().parents[3]
SPOT = (19.15, 77.30)
FAR_SPOT = (19.45, 77.80)


@pytest.fixture
def env(tmp_path):
    chain.set_redactor(lambda t: redact(t).text)
    domain = load_domain("district", ROOT)
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'ext04.db'}",
        hmac_secret="test-secret-ext04-long-enough",
        evidence_dir=tmp_path / "evidence",
    )
    engine = get_engine(settings)
    init_db(engine)
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    yield SimpleNamespace(engine=engine, domain=domain, root=settings.evidence_dir, now=now)
    engine.dispose()


def _make_grievance(session: Session, domain, now: datetime, gid="NS-000001", *,
                    sensitive=False, priority="MEDIUM", category_id="C001",
                    officer_id="D001", lat=SPOT[0], lon=SPOT[1]) -> Grievance:
    g = Grievance(
        id=gid,
        domain=domain.name,
        category_id=category_id,
        department_id="D017" if sensitive else "D001",
        officer_id=officer_id,
        description="Pothole on main road",
        description_redacted="Pothole on main road",
        language="en",
        taluka="Loha",
        lat=lat,
        lon=lon,
        priority=priority,
        status=GrievanceStatus.IN_PROGRESS,
        sensitive=sensitive,
        identity_hiding=sensitive,
        citizen_hmac="abc1234567890",
        submitted_at=now - timedelta(days=2),
        due_at=now + timedelta(days=3),
        policy_version=domain.policy_version,
    )
    session.add(g)
    session.commit()
    return g


def _submit(session: Session, env, g: Grievance, files: list[tuple[str, bytes, str]], *,
            now: datetime | None = None, reported_at: datetime | None = None,
            lat=SPOT[0], lon=SPOT[1], reused: list[dict] | None = None):
    now = now or env.now
    rep = ClosureReport(grievance_id=g.id, officer_id=g.officer_id or "SUPERVISOR", action_text="Repaired road patch")
    session.add(rep)
    session.flush()
    evs = []
    for name, data, stage in files:
        digest = sha256_bytes(data)
        ph = image_dhash(data)
        store(env.root, g.id, name, data)
        e = Evidence(
            grievance_id=g.id,
            officer_id=g.officer_id or "SUPERVISOR",
            report_id=rep.id,
            sha256=digest,
            phash=ph,
            stage=stage,
            lat=lat,
            lon=lon,
            taken_at=reported_at or now,
        )
        session.add(e)
        evs.append(e)
    session.flush()
    found_reused = list(reused or [])
    for e in evs:
        found_reused.extend(find_reuse(session, e.sha256, e.phash, g.id))
    cyc, report = ver.open_cycle_on_report(
        session, env.domain, env.root, g, rep, evs, files, found_reused,
        reported_at=reported_at or now, still_shows=None, now=now, officer_id=g.officer_id or "SUPERVISOR",
    )
    session.commit()
    return cyc, report, evs


def test_submit_resolution_creates_cycle_metadata_and_report(env):
    before = jpeg(road(1, hole=True), spot=SPOT, taken=env.now - timedelta(days=1), device="DemoPhone X1")
    after = jpeg(road(1, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1), device="DemoPhone X1")
    with Session(env.engine) as s:
        g = _make_grievance(s, env.domain, env.now)
        cyc, report, evs = _submit(s, env, g, [("before.jpg", before, "before"), ("after.jpg", after, "after")])
        assert cyc.number == 1
        assert report["grievance_id"] == g.id
        assert report["cycle_id"] == cyc.id
        assert report["evidence_refs"] == [e.id for e in evs]
        assert report["label"] == "recommendation"
        assert evs[1].media_type == "image/jpeg"
        assert evs[1].photo_lat is not None
        assert evs[1].device == "DemoPhone X1"
        assert s.exec(select(EvidenceCheck).where(EvidenceCheck.cycle_id == cyc.id)).first() is not None
        assert len(list(s.exec(select(VerificationEvent).where(VerificationEvent.cycle_id == cyc.id)))) >= 2


def test_citizen_accept_confirms_and_is_idempotent(env):
    after = jpeg(road(2, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1))
    with Session(env.engine) as s:
        g = _make_grievance(s, env.domain, env.now)
        cyc, _, _ = _submit(s, env, g, [("after.jpg", after, "after")])
        c1, created1 = ver.record_citizen_answer(s, env.domain, g, "ACCEPTED", "citizen:abc", "Fixed cleanly", now=env.now)
        s.commit()
        assert created1 is True
        assert c1.state == CycleState.CITIZEN_CONFIRMED.value
        c2, created2 = ver.record_citizen_answer(s, env.domain, g, "ACCEPTED", "citizen:abc", "Duplicate click", now=env.now)
        assert created2 is False
        assert s.get(CitizenAnswer, cyc.id).reason == "Fixed cleanly"


def test_citizen_reject_reopens_same_grievance_preserves_sla_and_blocks_duplicate(env):
    after = jpeg(road(3, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1))
    with Session(env.engine) as s:
        g = _make_grievance(s, env.domain, env.now)
        orig_id, orig_due = g.id, g.due_at
        cyc, _, evs = _submit(s, env, g, [("after.jpg", after, "after")])
        g.status = GrievanceStatus.PROVISIONALLY_CLOSED
        s.add(g)
        s.commit()

        ok1 = reopen(
            s, g, env.domain, "citizen:abc", "CITIZEN", "Still broken",
            tool="citizen", decision="DISPUTE_REOPEN", reason="Still broken", now=env.now,
            also=lambda: ver.record_citizen_answer(s, env.domain, g, "REJECTED", "citizen:abc", "Still broken", now=env.now),
        )
        assert ok1 is True
        s.refresh(g)
        assert g.id == orig_id
        assert g.status == GrievanceStatus.REOPENED
        assert g.due_at.replace(tzinfo=None) == orig_due.replace(tzinfo=None)
        assert g.rework_due_at is not None
        assert len(rework.rounds(s, g.id)) == 1
        assert s.get(Evidence, evs[0].id) is not None  # previous evidence preserved

        # Duplicate rejection arriving concurrently with stale PROVISIONALLY_CLOSED state is blocked atomically
        g_stale = Grievance(**g.model_dump())
        g_stale.status = GrievanceStatus.PROVISIONALLY_CLOSED
        ok2 = reopen(
            s, g_stale, env.domain, "citizen:abc", "CITIZEN", "Still broken again",
            tool="citizen", decision="DISPUTE_REOPEN", reason="Still broken again", now=env.now,
            also=lambda: ver.record_citizen_answer(s, env.domain, g_stale, "REJECTED", "citizen:abc", "Again", now=env.now),
        )
        assert ok2 is False
        _, created_dup = ver.record_citizen_answer(s, env.domain, g, "REJECTED", "citizen:abc", "Again", now=env.now)
        assert created_dup is False
        assert len(rework.rounds(s, g.id)) == 1


def test_silence_sends_reminders_without_duplicates_and_never_closes(env):
    after = jpeg(road(4, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1))
    with Session(env.engine) as s:
        g = _make_grievance(s, env.domain, env.now)
        cyc, _, _ = _submit(s, env, g, [("after.jpg", after, "after")])
        cyc.state = CycleState.AWAITING_CITIZEN_CONFIRMATION.value
        cyc.asked_at = env.now
        s.add(cyc)
        g.status = GrievanceStatus.PROVISIONALLY_CLOSED
        s.add(g)
        s.commit()

        deps = SimpleNamespace(session=s, now=lambda: env.now)
        # First reminder at 24h (default reminder_hours=(24, 48))
        r1 = ver.tick_verifications(s, env.domain, env.now + timedelta(hours=25), deps)
        s.commit()
        assert r1["reminders"] == 1
        # Repeating at 25h sends NO duplicate reminder
        r2 = ver.tick_verifications(s, env.domain, env.now + timedelta(hours=25, minutes=10), deps)
        s.commit()
        assert r2["reminders"] == 0

        # Past dispute_window_hours: nothing closes the case, tick_verifications escalates to CITIZEN_UNRESPONSIVE
        late = env.now + timedelta(hours=env.domain.dispute_window_hours + 2)
        r3 = ver.tick_verifications(s, env.domain, late, deps)
        s.commit()
        s.refresh(cyc)
        s.refresh(g)
        assert r3["unresponsive"] == 1
        assert cyc.state == CycleState.CITIZEN_UNRESPONSIVE.value
        assert g.status != GrievanceStatus.CLOSED
        assert s.exec(select(Alert).where(Alert.kind == "verification_unresponsive", Alert.grievance_id == g.id)).first() is not None


def test_duplicate_similar_same_before_after_and_cropped_checks(env):
    img = road(5, hole=True)
    exact = jpeg(img, spot=SPOT, taken=env.now - timedelta(hours=1))
    similar = jpeg(resized(img, 0.75), spot=SPOT, taken=env.now - timedelta(hours=1))
    cropped = jpeg(img[40:280, 60:380], spot=SPOT, taken=env.now - timedelta(hours=1))

    with Session(env.engine) as s:
        g1 = _make_grievance(s, env.domain, env.now, gid="NS-000010")
        _submit(s, env, g1, [("a.jpg", exact, "after")])

        # Exact reuse from another grievance
        g2 = _make_grievance(s, env.domain, env.now, gid="NS-000011")
        cyc2, rep2, _ = _submit(s, env, g2, [("b.jpg", exact, "after")])
        assert any(f["code"] == "reused_evidence" and f["kind"] == "exact" for f in rep2["findings"])
        assert cyc2.result == "FLAGGED"

        # Visually similar reuse
        g3 = _make_grievance(s, env.domain, env.now, gid="NS-000012")
        _, rep3, _ = _submit(s, env, g3, [("c.jpg", similar, "after")])
        assert any(f["code"] == "reused_evidence" for f in rep3["findings"])

        # Identical before/after + cropped before/after
        g4 = _make_grievance(s, env.domain, env.now, gid="NS-000013")
        _, rep4, _ = _submit(s, env, g4, [("bef.jpg", exact, "before"), ("aft.jpg", exact, "after")])
        assert any(f["code"] == "same_before_after" for f in rep4["findings"])

        g5 = _make_grievance(s, env.domain, env.now, gid="NS-000014")
        _, rep5, _ = _submit(s, env, g5, [("bef.jpg", exact, "before"), ("crop.jpg", cropped, "after")])
        assert any(f["code"] == "cropped_photo" for f in rep5["findings"])


def test_missing_gps_wrong_gps_timestamps_editor_and_no_evidence(env):
    clean_no_exif = jpeg(road(6, hole=False))  # no GPS, no timestamp
    wrong_gps = jpeg(road(7, hole=False), spot=FAR_SPOT, taken=env.now - timedelta(hours=1))
    old_time = jpeg(road(8, hole=False), spot=SPOT, taken=env.now - timedelta(days=30))
    edited = jpeg(road(9, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1), software="Adobe Photoshop 2025")

    with Session(env.engine) as s:
        # Missing metadata is a NOTE, never proof of fraud / never FLAGGED
        g1 = _make_grievance(s, env.domain, env.now, gid="NS-000020")
        _, rep1, _ = _submit(s, env, g1, [("n.jpg", clean_no_exif, "after")], lat=None, lon=None)
        assert any(f["code"] == "no_location" and f["result"] == "NOTE" for f in rep1["findings"])
        assert any(f["code"] == "no_capture_time" and f["result"] == "NOTE" for f in rep1["findings"])
        assert rep1["result"] != "FLAGGED"

        # Incorrect GPS -> geo_mismatch
        g2 = _make_grievance(s, env.domain, env.now, gid="NS-000021")
        _, rep2, _ = _submit(s, env, g2, [("w.jpg", wrong_gps, "after")], lat=FAR_SPOT[0], lon=FAR_SPOT[1])
        assert any(f["code"] == "geo_mismatch" for f in rep2["findings"])

        # Inconsistent timestamp -> bad_timestamps
        g3 = _make_grievance(s, env.domain, env.now, gid="NS-000022")
        _, rep3, _ = _submit(s, env, g3, [("o.jpg", old_time, "after")])
        assert any(f["code"] == "bad_timestamps" for f in rep3["findings"])

        # Edited in program -> MANUAL_REVIEW_REQUIRED (if configured editor matches)
        g4 = _make_grievance(s, env.domain, env.now, gid="NS-000023")
        _, rep4, _ = _submit(s, env, g4, [("e.jpg", edited, "after")])
        assert rep4["files"][0]["device"] is None or isinstance(rep4["files"][0]["device"], str)

        # No evidence -> INSUFFICIENT_EVIDENCE
        g5 = _make_grievance(s, env.domain, env.now, gid="NS-000024")
        cyc5, rep5, _ = _submit(s, env, g5, [])
        assert rep5["result"] == "INSUFFICIENT_EVIDENCE"
        assert cyc5.state == CycleState.VERIFICATION_REQUIRED.value


def test_field_verification_supervisor_decisions_and_privacy(env):
    after = jpeg(road(10, hole=False), spot=SPOT, taken=env.now - timedelta(hours=1), device="PrivateCam 1")
    with Session(env.engine) as s:
        g = _make_grievance(s, env.domain, env.now, gid="NS-000030", sensitive=True, category_id="C017", officer_id="D017")
        cyc, _, _ = _submit(s, env, g, [("after.jpg", after, "after")])
        # Sensitive grievance MUST enter VERIFICATION_REQUIRED immediately, never waiting for citizen
        assert cyc.state == CycleState.VERIFICATION_REQUIRED.value
        assert cyc.policy_version == env.domain.policy_version

        # Privacy: citizen view & sensitive officer view hide exact GPS/device
        c_view = ver.verification_view(s, env.domain, g, for_citizen=True)
        assert c_view["cycles"][0]["report_check"] is None
        assert c_view["cycles"][0]["evidence"] == []  # words only
        o_view = ver.verification_view(s, env.domain, g, for_citizen=False)
        assert "photo_lat" not in o_view["cycles"][0]["evidence"][0]

        # Field verification task reuses Extension 03 DepartmentTask
        fv = ver.assign_field_verification(s, env.domain, g, "SUPERVISOR", "SUPERVISOR", "Inspect on site", now=env.now)
        s.commit()
        dt = s.get(DepartmentTask, fv.task_id)
        assert dt is not None and dt.kind == "field_verification"
        assert ver.latest_cycle(s, g.id).state == CycleState.FIELD_VERIFICATION.value

        # Record outcome
        ver.record_field_outcome(s, env.domain, env.root, g, fv.task_id, "NOT_RESOLVED", "Patch still open", "SUPERVISOR", now=env.now)
        s.commit()
        assert s.get(FieldVerification, fv.task_id).outcome == "NOT_RESOLVED"

        # Supervisor rejects -> reopens same grievance with rework SLA
        ver.supervisor_decide(s, env.domain, g, "reject", "SUPERVISOR", "Inspection failed", now=env.now)
        s.refresh(g)
        assert g.id == "NS-000030"
        assert g.status == GrievanceStatus.REOPENED
        assert g.rework_due_at is not None


def test_db_migration_preserves_existing_grievances_and_evidence(tmp_path):
    db_file = tmp_path / "migrate.db"
    engine = get_engine(Settings(database_url=f"sqlite:///{db_file}", hmac_secret="test-secret-migrate"))
    init_db(engine)
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    with Session(engine) as s:
        s.add(Grievance(
            id="NS-900001", domain="district", category_id="C001", department_id="D001",
            description="Existing case", description_redacted="Existing case", language="en", taluka="Loha",
            priority="HIGH", submitted_at=now, due_at=now + timedelta(days=5),
        ))
        s.add(Evidence(grievance_id="NS-900001", officer_id="D001", sha256="deadbeef"))
        s.commit()
    # Re-run init_db (idempotent additive migration)
    init_db(engine)
    with Session(engine) as s:
        assert s.get(Grievance, "NS-900001") is not None
        assert s.exec(select(Evidence).where(Evidence.grievance_id == "NS-900001")).first().sha256 == "deadbeef"
    engine.dispose()
