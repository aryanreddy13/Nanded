"""Citizen photo -> category suggestion. Nothing is stored; the citizen decides; Shield cases are never analysed."""
import json

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Draft, Evidence, LedgerEntry
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.vision.base import PhotoError, VisionError
from tests.auth import staff_client
from tests.vision.fakes import FakeVision


@pytest.fixture
def make(tmp_path):
    clients = []

    def _make(vision, category="C001"):
        llm = FakeLLM({IntakeDraftLLM: lambda s, u: IntakeDraftLLM(
            category_id=category, description="x", taluka="Loha", language="en", confidence=0.9)})
        app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}", hmac_secret="t", llm_provider="fake",
                                  evidence_dir=tmp_path / "ev"), seed=True, llm=llm)
        c = staff_client(app)
        c.__enter__()
        clients.append(c)
        app.state.vision = vision
        return c, app

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def photo(c, data=b"img", **form):
    return c.post("/api/intake/photo", data={"session_id": "s1", "language": "en", **form},
                  files={"photo": ("p.jpg", data, "image/jpeg")})


def draft(c, text="Something is wrong near Loha bus stand"):
    return c.post("/api/intake/draft", json={"session_id": "s1", "text": text}).json()["draft_id"]


def records(app):
    with Session(app.state.engine) as s:
        return [json.loads(e.record_json) for e in s.exec(select(LedgerEntry))]


def test_confident_photo_suggests_a_category_and_is_logged_not_stored(make, tmp_path):
    c, app = make(FakeVision(("pothole", 0.91), ("blocked_drain", 0.2)))
    r = photo(c)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "suggested" and b["label_kind"] == "recommendation" and b["message"]
    assert [x["category_id"] for x in b["suggestions"]] == ["C001", "C008"] and b["suggestions"][0]["label"]
    rec = next(x for x in records(app) if x["tool"] == "photo_category")
    assert rec["actor"] == "AI_SYSTEM" and rec["model"] == "fake-vision" and rec["confidence"] == 0.91
    with Session(app.state.engine) as s:
        assert not s.exec(select(Evidence)).all() and not s.exec(select(Draft)).all()
    assert not (tmp_path / "ev").exists()


def test_low_confidence_and_unmapped_and_no_issue_leave_it_to_the_citizen(make):
    c, app = make(FakeVision(("pothole", 0.4)))
    assert photo(c).json()["status"] == "unsure"
    app.state.vision = FakeVision(("illegal_parking", 0.95))
    b = photo(c).json()
    assert b["status"] == "no_match" and b["suggestions"] == []
    app.state.vision = FakeVision(clear=False)
    assert photo(c).json()["status"] == "no_match"


def test_photo_that_agrees_with_the_draft_says_so_and_never_changes_the_draft(make):
    c, app = make(FakeVision(("pothole", 0.9)))
    d = draft(c)
    assert photo(c, draft_id=d).json()["status"] == "matches"
    app.state.vision = FakeVision(("blocked_drain", 0.9))
    assert photo(c, draft_id=d).json()["status"] == "suggested"
    with Session(app.state.engine) as s:
        assert json.loads(s.get(Draft, d).payload_json)["category_suggestion"]["category_id"] == "C001"


def test_shield_draft_is_never_analysed(make):
    c, app = make(FakeVision(("pothole", 0.9)))
    sens = next(x.category_id for x in app.state.domain.categories.values() if x.sensitive)
    c2, app2 = make(FakeVision(("pothole", 0.9)), category=sens)
    b = photo(c2, draft_id=draft(c2)).json()
    assert b["status"] == "skipped" and b["suggestions"] == [] and app2.state.vision.calls == 0


def test_off_or_failing_model_is_unavailable_not_an_error(make):
    c, app = make(None)
    assert photo(c).json()["status"] == "unavailable" and c.get("/health").json()["photo_check"] is False
    app.state.vision = FakeVision(error=VisionError("no weights"))
    assert photo(c).json()["status"] == "unavailable" and c.get("/health").json()["photo_check"] is True


def test_bad_uploads(make):
    c, app = make(FakeVision(error=PhotoError("unreadable")))
    assert photo(c).status_code == 422
    assert photo(c, data=b"0" * (10 * 1024 * 1024 + 1)).status_code == 413
    assert photo(c, draft_id="nope").status_code == 404
