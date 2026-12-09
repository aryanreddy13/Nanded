"""Runs demo scenarios 1 and 2 in-process (TestClient + FakeLLM): no network, no models."""
import importlib.util
import json

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app

spec = importlib.util.spec_from_file_location("demo", REPO_ROOT / "scripts" / "demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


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
                                      confidence=0.95, reasoning_summary="road damage, PWD")]})
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'demo.db'}", hmac_secret="t", llm_provider="fake",
                              demo_mode=True),
                     seed=True, llm=llm)
    with TestClient(app) as c:
        yield c, llm


def test_scenario_1_text(client, capsys):
    c, _ = client
    assert demo.scenario_1(c) is True
    out = capsys.readouterr().out
    assert "SCENARIO 1: PASS" in out and "ASSIGNED" in out


def test_scenario_2_shield(client, capsys):
    c, llm = client
    assert demo.scenario_2(c) is True
    out = capsys.readouterr().out
    assert "SCENARIO 2: PASS" in out and "RULE-1" in out
    refusal = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["tool"] == "ai_suggest"]
    assert refusal and refusal[-1]["decision"] == "REFUSED" and refusal[-1]["policy_rule"] == "RULE-1"
    assert not any(cl["schema"] == "AuditLLM" and "पाठलाग" in cl["user"] for cl in llm.calls)  # shielded: no LLM audit


def test_ai_suggest_allows_nothing_irreversible(client):
    c, _ = client
    assert c.post("/api/review/NS-404/ai-suggest", json={"action": "close", "reasoning_summary": "x", "confidence": 1},
                  headers={"X-User-Id": "o"}).status_code == 404
