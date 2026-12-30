"""Task 2.1: the same citizen re-reporting the same issue in the same place/window gets the existing ID back."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app


def _intake(system, user):
    return IntakeDraftLLM(category_id="C001", description="Potholes near Loha bus stand", taluka="Loha",
                          locality="Loha Town", urgency="medium", language="en", confidence=0.9,
                          summary_en="potholes", sentiment="calm", english_text="Potholes near Loha bus stand")


def _audit(system, user):
    return AuditLLM(category_id="C001", department_id="D001", priority="HIGH", sensitive=False, confidence=0.9,
                    reasoning_summary="road damage")


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'r.db'}", hmac_secret="t", llm_provider="fake")
    app = create_app(settings, seed=True, llm=FakeLLM({IntakeDraftLLM: _intake, AuditLLM: _audit}))
    with TestClient(app) as c:
        yield c, app


def _submit(c, phone):
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "Potholes near Loha bus stand"}).json()
    return c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": phone})


def test_same_person_resubmission_returns_existing_id(client):
    c, app = client
    first = _submit(c, "9876543210")
    assert first.status_code == 201
    again = _submit(c, "+91 98765 43210")
    assert again.status_code == 200
    said = again.json()
    assert (said["grievance_id"], said["resubmission"], said["emergency"]) == (first.json()["grievance_id"], True, False)
    assert said["same"]["people"] == 1 and said["same"]["choices"] == ["details", "urgent", "different"]
    with Session(app.state.engine) as s:
        assert len(s.exec(select(Grievance)).all()) == 1


def test_different_citizen_same_issue_is_a_new_grievance(client):
    c, app = client
    a = _submit(c, "9876543210").json()["grievance_id"]
    b = _submit(c, "9123456780")
    assert b.status_code == 201 and b.json()["grievance_id"] != a
    with Session(app.state.engine) as s:
        rows = s.exec(select(Grievance)).all()
        assert len(rows) == 2
        assert rows[0].same_issue_fp == rows[1].same_issue_fp  # same issue, place, window
        assert rows[0].same_person_fp != rows[1].same_person_fp


def test_anonymous_submissions_never_collapse(client):
    c, app = client
    assert _submit(c, None).status_code == 201
    assert _submit(c, None).status_code == 201
