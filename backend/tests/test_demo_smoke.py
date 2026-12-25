"""Runs demo scenarios 1-3 in-process (TestClient + FakeLLM): no network, no models."""
import importlib.util
import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.config import REPO_ROOT, Settings
from app.db.models import OfficerCredential
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, ClosureConsistencyLLM, IntakeDraftLLM
from app.main import create_app
from tests.auth import auth

spec = importlib.util.spec_from_file_location("demo", REPO_ROOT / "scripts" / "demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


@pytest.fixture(autouse=True)
def officer_password(monkeypatch):
    monkeypatch.setenv("OFFICER_PASSWORD", "demo-password")


def with_logins(app):
    """Every district officer can log in; one shared hash keeps the fixture fast. The demo logs in itself."""
    hashed = hash_password("demo-password")
    with Session(app.state.engine) as s:
        s.add_all(OfficerCredential(domain="district", officer_id=o, password_hash=hashed) for o in app.state.domain.officers)
        s.commit()


def intake_script():
    """Turn 1: pothole, no place. Turn 2+: taluka given. Women-safety text -> the sensitive category."""
    def respond(system, user):
        if "पाठलाग" in user or "follows" in user:
            return IntakeDraftLLM(category_id="C017", description=user, taluka="Nanded", language="mr", confidence=0.9,
                                  summary_en="safety concern", sentiment="distressed")
        taluka = "Loha" if ("लोहा" in user or "Loha" in user) else None
        return IntakeDraftLLM(category_id="C001", description=user, taluka=taluka, language="mr", confidence=0.92,
                              summary_en="large potholes on road", sentiment="frustrated")
    return respond


@pytest.fixture
def client(tmp_path):
    llm = FakeLLM({IntakeDraftLLM: intake_script(),
                   AuditLLM: [AuditLLM(category_id="C001", department_id="D001", priority="HIGH", sensitive=False,
                                      confidence=0.95, reasoning_summary="road damage, PWD")],
                   ClosureConsistencyLLM: [ClosureConsistencyLLM(addresses_complaint=True, paperwork_only=False,
                                                                 confidence=0.9, reasoning_summary="potholes filled")]})
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'demo.db'}", hmac_secret="t", llm_provider="fake",
                              demo_mode=True),
                     seed=True, llm=llm)
    with TestClient(app) as c:
        with_logins(app)
        yield c, llm


def test_scenario_1_text(client, capsys):
    c, _ = client
    assert demo.scenario_1(c) is True
    out = capsys.readouterr().out
    assert "SCENARIO 1: PASS" in out and "ASSIGNED" in out and "auto-resolved" in out


def test_scenario_2_shield(client, capsys):
    c, llm = client
    assert demo.scenario_2(c) is True
    out = capsys.readouterr().out
    assert "SCENARIO 2: PASS" in out and "RULE-1" in out
    refusal = [e["record"] for e in c.get("/api/audit-logs", headers=auth()).json() if e["record"]["tool"] == "ai_suggest"]
    assert refusal and refusal[-1]["decision"] == "REFUSED" and refusal[-1]["policy_rule"] == "RULE-1"
    assert not any(cl["schema"] == "AuditLLM" and "पाठलाग" in cl["user"] for cl in llm.calls)  # shielded: no LLM audit


def test_ai_suggest_allows_nothing_irreversible(client):
    c, _ = client
    assert c.post("/api/review/NS-404/ai-suggest", json={"action": "close", "reasoning_summary": "x", "confidence": 1},
                  headers=auth()).status_code == 404



def make_testset_app(tmp_path, name):
    """App + FakeLLM that answers intake from the test set (so taluka/locality are those of the item)."""
    from app.llm.schemas import DuplicateJudgeLLM

    items = json.loads((REPO_ROOT / "data/test/multilingual_complaints.json").read_text(encoding="utf-8"))
    by_text = {i["text"]: i for i in items}
    holder = {}

    def intake(system, user):
        item = next((v for t, v in by_text.items() if t in user), None) or next(iter(by_text.values()))
        return IntakeDraftLLM(category_id=item["category_id"], description=item["text"], taluka=item["taluka"],
                              locality=item["locality"], urgency="medium", language=item["lang"], confidence=0.92,
                              summary_en=item["english_text"][:200], sentiment="frustrated",
                              english_text=item["english_text"])

    def audit(system, user):
        item = next((v for t, v in by_text.items() if t in user), None) or next(i for i in items if i["dup_group"])
        cat = holder["app"].state.domain.categories[item["category_id"]]
        return AuditLLM(category_id=cat.category_id, department_id=cat.responsible_department_id,
                        priority=cat.default_priority, sensitive=False, confidence=0.95, reasoning_summary="consistent")

    llm = FakeLLM({IntakeDraftLLM: intake, AuditLLM: audit,
                   DuplicateJudgeLLM: lambda s, u: DuplicateJudgeLLM(same_issue=True, confidence=0.9,
                                                                      reasoning_summary="same place and issue"),
                   ClosureConsistencyLLM: lambda s, u: ClosureConsistencyLLM(
                       addresses_complaint=True, paperwork_only=False, confidence=0.8, reasoning_summary="generic note")})
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / name}", hmac_secret="t", llm_provider="fake",
                              demo_mode=True), seed=True, llm=llm)
    holder["app"] = app
    return app


def test_scenario_3_duplicates_and_watchdog(tmp_path, capsys):
    with TestClient(make_testset_app(tmp_path, "demo3.db")) as c:
        with_logins(c.app)
        assert demo.scenario_3(c) is True, capsys.readouterr().out
    out = capsys.readouterr().out
    assert "SCENARIO 3: PASS" in out and "escalated before the breach" in out


def test_scenario_4_suspicious_closure_and_dispute(tmp_path, capsys):
    with TestClient(make_testset_app(tmp_path, "demo4.db")) as c:
        with_logins(c.app)
        assert demo.scenario_4(c) is True, capsys.readouterr().out
    out = capsys.readouterr().out
    assert "SCENARIO 4: PASS" in out and "REOPENED" in out and "geo_mismatch" in out
