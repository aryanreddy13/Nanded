import json
import sys
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.agents.deps import Deps
from app.agents.graph import run_pipeline
from app.config import REPO_ROOT
from app.core.auditor import ConformalCalibrator
from app.core.fcaw.profiles import load_profiles
from app.core.models.case_memory import CaseMemory
from app.core.models.embeddings import HashEmbedder
from app.db.models import Grievance, GrievanceStatus, HistoricalCase, LedgerEntry, ReviewItem, OutboxMessage
from app.db.seed import seed_domain
from app.domain.loader import load_domain
from app.ledger.chain import verify
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM
from app.notify.channels import Notifier

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
PLAIN = DOMAIN.categories[next(c for c, v in DOMAIN.categories.items() if not v.sensitive and v.auto_resolution_allowed)]
SENS = next(c for c in DOMAIN.categories.values() if c.sensitive)


class StubMemory:
    """Precedents from the grievance's own department: these tests exercise the graph, not retrieval."""

    def similar(self, text, k=5):
        from app.core.models.case_memory import Precedent

        return [Precedent(grievance_id=f"GRV-{i:05d}", category_id=PLAIN.category_id,
                          department_id=PLAIN.responsible_department_id, similarity=0.8, resolution_days=3,
                          outcome="Closed", citizen_feedback="Satisfied", sla_days=PLAIN.sla_days, sensitive=False,
                          complaint_text="road damaged") for i in range(k)]


@pytest.fixture
def env():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, DOMAIN)
    return engine, StubMemory()


def test_pipeline_runs_with_real_case_memory():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, DOMAIN)
        memory = CaseMemory.build(list(s.exec(select(HistoricalCase))), HashEmbedder())
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status in (GrievanceStatus.ASSIGNED, GrievanceStatus.HUMAN_REVIEW)  # either is a valid outcome
        assert verify(s).ok


def make_grievance(s, category, text="Big potholes on main road near Loha bus stand", taluka="Loha", gid="NS-000001"):
    g = Grievance(id=gid, domain="district", category_id=category.category_id if category else None,
                  department_id=category.responsible_department_id if category else None,
                  description=text + " call 9876543210", description_redacted=text + " call [PHONE]", language="en",
                  taluka=taluka, priority=category.default_priority.value if category else "MEDIUM",
                  sensitive=bool(category and category.sensitive), intake_confidence=0.9,
                  status=GrievanceStatus.SUBMITTED if category else GrievanceStatus.HUMAN_REVIEW,
                  submitted_at=NOW, due_at=NOW + timedelta(days=1))
    s.add(g)
    s.commit()
    return g


def audit_ok(category, priority=None):
    return AuditLLM(category_id=category.category_id, department_id=category.responsible_department_id,
                    priority=priority or category.default_priority, sensitive=category.sensitive, confidence=0.95,
                    reasoning_summary="consistent with road damage")


def deps(s, memory, llm, notifier=None):
    return Deps(session=s, domain=DOMAIN, llm=llm, case_memory=memory, calibrator=ConformalCalibrator(),
                profiles=PROFILES, tiers=TIERS, now=lambda: NOW, notifier=notifier)


def ai_entries(s):
    return [json.loads(e.record_json) for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq))]


def test_plain_case_assigned_and_logged(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        state = run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status == GrievanceStatus.ASSIGNED and g.officer_id
        assert g.priority_score is not None and g.due_at == NOW + timedelta(days=PLAIN.sla_days)
        entries = ai_entries(s)
        assert [e["tool"] for e in entries] == ["policy_guard", "case_memory", "router", "duplicates", "auditor", "dispatch"]
        for e in entries:
            assert e["actor"] == "AI_SYSTEM" and e["record_id"] == "NS-000001"
            assert {"model", "confidence", "timestamp", "reasoning_summary", "policy_rule", "decision"} <= set(e)
        assert entries[-1]["decision"] == "ASSIGN"
        assert verify(s).ok
        assert state["route"]["officer_id"] == g.officer_id


def test_sensitive_case_goes_to_the_protected_department_and_no_llm(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, SENS, text="a man follows my daughter from the bus stop")
        fake = FakeLLM({AuditLLM: [audit_ok(SENS)]})
        run_pipeline(deps(s, memory, fake, Notifier.mock(s)), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status == GrievanceStatus.ASSIGNED and g.officer_id == g.department_id == SENS.responsible_department_id
        assert fake.calls == []  # Shield Mode: no LLM sees the case
        assert list(s.exec(select(ReviewItem).where(ReviewItem.grievance_id == "NS-000001"))) == []
        assert "officer:SUPERVISOR" in [m.recipient_ref for m in s.exec(select(OutboxMessage))]
        entries = ai_entries(s)
        assert entries[0]["policy_rule"] == "RULE-1"
        assert [e["decision"] for e in entries if e["tool"] == "dispatch"] == ["ASSIGN"]


def test_llm_failure_still_reaches_the_department_with_a_mark(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({}, raise_error=LLMError("429"))), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status == GrievanceStatus.ASSIGNED and g.officer_id == PLAIN.responsible_department_id and g.ai_unsure
        last = ai_entries(s)[-1]
        assert last["decision"] == "ASSIGN_UNSURE" and last["policy_rule"].startswith("RULE-12")
        assert list(s.exec(select(ReviewItem))) == []


def test_uncategorised_grievance_goes_to_human(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, None)
        run_pipeline(deps(s, memory, FakeLLM({})), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status == GrievanceStatus.HUMAN_REVIEW
        entries = ai_entries(s)
        assert len(entries) == 1 and entries[0]["decision"] == "UNIDENTIFIED" and entries[0]["policy_rule"] == "RULE-12"


def _unsure_to_the_department(monkeypatch, who="department"):
    a = DOMAIN.assignment.model_copy(update={"unsure_goes_to": who})
    monkeypatch.setattr(sys.modules[__name__], "DOMAIN", DOMAIN.model_copy(update={"assignment": a}))


def test_contradicting_departments_go_to_the_supervisor(env, monkeypatch):
    _unsure_to_the_department(monkeypatch, "supervisor")
    engine, memory = env
    other = next(c for c in DOMAIN.categories.values() if not c.sensitive and c.responsible_department_id != PLAIN.responsible_department_id)
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(other)]})), "NS-000001")
        g, item = s.get(Grievance, "NS-000001"), s.exec(select(ReviewItem)).one()
        assert (g.status, g.officer_id) == (GrievanceStatus.HUMAN_REVIEW, None)
        assert item.kind == "unidentified" and json.loads(item.payload_json)["cause"] == "conflict"


def test_where_configured_auditor_disagreement_marks_the_case_for_the_department(env, monkeypatch):
    engine, memory = env
    _unsure_to_the_department(monkeypatch)
    other = next(c for c in DOMAIN.categories.values()
                 if not c.sensitive and c.responsible_department_id != PLAIN.responsible_department_id)
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(other)]})), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.status == GrievanceStatus.ASSIGNED and g.officer_id == PLAIN.responsible_department_id and g.ai_unsure
        assert "department" in ai_entries(s)[-1]["reasoning_summary"]


def test_a_place_outside_the_area_is_for_the_supervisor(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, PLAIN, taluka="Mumbai City")
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert g.officer_id is None
        assert any(i.kind == "unidentified" for i in s.exec(select(ReviewItem)))


def test_no_raw_text_in_ledger(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        blob = " ".join(e.record_json for e in s.exec(select(LedgerEntry)))
        assert "9876543210" not in blob


def _twin(s, category, gid, citizen=None, locality="Loha Town", text="Big potholes on main road near Loha bus stand"):
    from app.core.models.duplicates import fingerprint

    g = make_grievance(s, category, text=text, gid=gid)
    g.locality, g.english_text, g.citizen_hmac = locality, text, citizen
    fingerprint(g, DOMAIN)
    s.add(g)
    s.commit()
    return g


def test_duplicate_suggestion_is_review_item_never_a_link(env):
    engine, memory = env
    with Session(engine) as s:
        _twin(s, PLAIN, "NS-000001")
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        _twin(s, PLAIN, "NS-000002")
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000002")
        items = s.exec(select(ReviewItem).where(ReviewItem.kind == "dup")).all()
        assert [(i.grievance_id, i.related_id) for i in items] == [("NS-000002", "NS-000001")]
        payload = json.loads(items[0].payload_json)
        assert payload["fcaw"]["label"] == "recommendation" and payload["fcaw"]["score"] >= 0.75
        assert all(g.incident_id is None for g in s.exec(select(Grievance)))  # RULE-4: suggestion only
        dup = [e for e in ai_entries(s) if e["tool"] == "duplicates" and e["record_id"] == "NS-000002"]
        assert dup[0]["decision"] == "SUGGEST_DUPLICATE" and dup[0]["policy_rule"] == "RULE-4"
        assert verify(s).ok


def test_sensitive_duplicate_raises_pattern_alert_not_review(env):
    from app.db.models import Alert

    engine, memory = env
    with Session(engine) as s:
        _twin(s, SENS, "NS-000001", text="wire hanging and sparking near fort road")
        run_pipeline(deps(s, memory, FakeLLM({})), "NS-000001")
        _twin(s, SENS, "NS-000002", text="wire hanging and sparking near fort road")
        run_pipeline(deps(s, memory, FakeLLM({})), "NS-000002")
        assert not s.exec(select(ReviewItem).where(ReviewItem.kind == "dup")).all()
        alerts = s.exec(select(Alert).where(Alert.kind == "pattern")).all()
        assert len(alerts) == 1 and alerts[0].grievance_id == "NS-000002"
        assert "wire" not in alerts[0].message  # alerts never carry sensitive text
        assert SENS.responsible_department_id in alerts[0].message


def test_router_counts_distinct_citizens_not_submissions(env):
    """RULE-10: three different citizens reporting the same issue raise priority; one citizen three times does not."""
    engine, memory = env
    with Session(engine) as s:
        for i in range(3):
            _twin(s, PLAIN, f"NS-00000{i + 1}", citizen=f"h{i}")
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000003")
        many = s.get(Grievance, "NS-000003").priority_score
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, DOMAIN)
        for i in range(3):
            _twin(s, PLAIN, f"NS-00000{i + 1}", citizen="same")
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000003")
        one = s.get(Grievance, "NS-000003").priority_score
    assert many > one


def test_router_stores_delay_estimate_as_recommendation(env):
    from app.core.models.delay import DelayModel, cases_from_history

    engine, memory = env
    with Session(engine) as s:
        hist = list(s.exec(select(HistoricalCase)))
        model = DelayModel().fit(cases_from_history(hist, max(h.submission_date for h in hist)))
        make_grievance(s, PLAIN)
        d = deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]}))
        d.delay_model = model
        run_pipeline(d, "NS-000001")
        g = s.get(Grievance, "NS-000001")
        assert 0 <= g.p_miss <= 1 and g.eta_low <= g.eta_high
        router = next(e for e in ai_entries(s) if e["tool"] == "router")
        assert "p_miss" in router["reasoning_summary"]


def test_pipeline_without_delay_model_still_routes(env):
    engine, memory = env
    with Session(engine) as s:
        make_grievance(s, PLAIN)
        run_pipeline(deps(s, memory, FakeLLM({AuditLLM: [audit_ok(PLAIN)]})), "NS-000001")
        assert s.get(Grievance, "NS-000001").p_miss is None
