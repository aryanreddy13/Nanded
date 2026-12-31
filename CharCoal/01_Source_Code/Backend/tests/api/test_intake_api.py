import hashlib

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from tests.auth import staff_client


def _draft_for(category_id, taluka="Loha"):
    def respond(system, user):
        return IntakeDraftLLM(category_id=category_id, description=user[-200:], taluka=taluka, locality=None,
                              urgency="medium", language="en", confidence=0.9, summary_en="issue", sentiment="calm")
    return respond


@pytest.fixture
def make_client(tmp_path):
    clients = []

    def _make(category_id, taluka="Loha"):
        settings = Settings(database_url=f"sqlite:///{tmp_path / 'intake.db'}", hmac_secret="t", llm_provider="fake")
        app = create_app(settings, seed=True, llm=FakeLLM({IntakeDraftLLM: _draft_for(category_id, taluka)}))
        c = staff_client(app)
        c.__enter__()
        clients.append(c)
        return c, app

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def _plain(c):
    return next(x["category_id"] for x in c.get("/api/categories").json() if not x["sensitive"] and not x["identity_hiding"])


def _sensitive(c):
    return next(x["category_id"] for x in c.get("/api/categories").json() if x["sensitive"] and x["identity_hiding"])


def test_submit_requires_confirmed_ready_draft(make_client):
    c, _ = make_client("C001", taluka=None)
    d = c.post("/api/intake/draft", json={"session_id": "s1", "text": "road broken"}).json()
    assert not d["ready_to_confirm"]
    assert c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).status_code == 409
    assert c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": False}).status_code == 400
    assert c.post("/api/grievances", json={"draft_id": "nope", "confirm": True}).status_code == 404


def test_submit_stores_only_hmac_phone_and_raw_text(make_client):
    c, app = make_client("C001")
    d = c.post("/api/intake/draft", json={"session_id": "s1", "text": "Potholes near Loha bus stand, call 9876543210"}).json()
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": "+91 98765 43210"})
    assert r.status_code == 201
    gid = r.json()["grievance_id"]
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
    assert g.citizen_hmac and len(g.citizen_hmac) == 64
    assert "9876543210" in g.description  # stored record keeps raw text for agents/officers
    assert "9876543210" not in g.description_redacted
    assert "98765" not in g.citizen_hmac
    assert g.due_at > g.submitted_at


def test_sensitive_submit_returns_case_token_once(make_client):
    c, app = make_client(None)
    sens = _sensitive(c)
    app.state.llm = FakeLLM({IntakeDraftLLM: _draft_for(sens)})
    d = c.post("/api/intake/draft", json={"session_id": "s2", "text": "a man follows my daughter daily"}).json()
    assert d["shield"]
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": "9876543210"})
    assert r.status_code == 201 and r.json()["case_token"]
    token = r.json()["case_token"]
    with Session(app.state.engine) as s:
        g = s.get(Grievance, r.json()["grievance_id"])
    assert g.shield_token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert g.citizen_hmac is None  # identity hiding: no linkable identity stored
    again = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True})
    assert again.status_code == 409 and "case_token" not in again.json()


def test_draft_text_length_limited(make_client):
    c, _ = make_client("C001")
    assert c.post("/api/intake/draft", json={"session_id": "s", "text": ""}).status_code == 422
    assert c.post("/api/intake/draft", json={"session_id": "s", "text": "x" * 5001}).status_code == 422


def test_confirm_must_be_literal_true(make_client):
    c, _ = make_client("C001")
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "Potholes near Loha bus stand"}).json()
    assert c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": "yes"}).status_code == 422


def test_submit_runs_pipeline_and_logs(make_client):
    c, _ = make_client("C001")  # FakeLLM has no AuditLLM script -> the auditor fails -> the department gets it with a mark
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "Potholes near Loha bus stand"}).json()
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True})
    assert r.json()["status"] == "ASSIGNED"
    assert c.get(f"/api/grievances/{r.json()['grievance_id']}").json()["handover"]["ai_unsure"]
    tools = [e["record"]["tool"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "AI_SYSTEM" and not e["record"]["tool"].startswith("notify")]
    assert tools[0] == "intake" and sorted(tools[1:]) == sorted(["policy_guard", "case_memory", "router", "duplicates", "auditor", "dispatch", "priority"])
    beside = ("duplicates", "priority")  # these run side by side with the steps that build on each other
    assert [t for t in tools if t not in beside] == ["intake", "policy_guard", "case_memory", "router", "auditor", "dispatch"]
    assert c.get("/api/audit-logs/verify").json()["ok"]


def test_sensitive_submit_is_shielded_by_pipeline(make_client):
    c, app = make_client(None)
    sens = _sensitive(c)
    app.state.llm = FakeLLM({IntakeDraftLLM: _draft_for(sens)})
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "a man follows my daughter daily"}).json()
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True})
    assert r.json()["status"] == "ASSIGNED"
    first = next(e for e in c.get("/api/audit-logs").json() if e["record"]["tool"] == "policy_guard")
    assert first["record"]["policy_rule"] == "RULE-1"


def test_draft_text_capped_across_turns(make_client):
    c, _ = make_client("C001", taluka=None)
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "a" * 1500, "language": "mr"}).json()
    r = c.post("/api/intake/draft", json={"session_id": "s", "text": "b" * 600, "language": "mr", "draft_id": d["draft_id"]})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "draft_too_long" and detail["max_chars"] == 2000 and "2000" in detail["message"]
    assert any("ऀ" <= ch <= "ॿ" for ch in detail["message"])  # in the citizen's language
    assert c.post("/api/intake/draft", json={"session_id": "s", "text": "x" * 2001}).status_code == 422


def test_submit_stores_redacted_english_text(make_client):
    c, app = make_client("C001")
    d = c.post("/api/intake/draft", json={"session_id": "s9", "text": "Potholes near Loha bus stand, call 9876543210"}).json()
    gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).json()["grievance_id"]
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
    assert g.english_text and "Potholes" in g.english_text and "9876543210" not in g.english_text


def test_out_of_district_submit_anyway_creates_unverified_human_review(make_client):
    c, app = make_client("C001", taluka="Hyderabad")
    d = c.post("/api/intake/draft", json={"session_id": "s-ooj", "text": "Water leak near Charminar Hyderabad"}).json()
    assert d["out_of_jurisdiction"] is True
    assert d["allow_unverified_location"] is True
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "allow_unverified_location": True})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "HUMAN_REVIEW"
    with Session(app.state.engine) as s:
        g = s.get(Grievance, body["grievance_id"])
        assert g.location_status == "UNVERIFIED"
        assert g.department_id == "D020"
    q = c.get("/api/review-queue").json()
    assert any(item["grievance_id"] == body["grievance_id"] and item["kind"] == "unidentified" and "not in this portal's area" in item["reason"] for item in q)


def test_case_outside_the_district_goes_to_a_human_with_no_officer(make_client):
    c, app = make_client("C001", taluka="Mumbai")
    d = c.post("/api/intake/draft", json={"session_id": "s-mum", "text": "Potholes on the road in Mumbai"}).json()
    assert d["ready_to_confirm"] is True
    body = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).json()
    with Session(app.state.engine) as s:
        g = s.get(Grievance, body["grievance_id"])
        assert (g.taluka, g.officer_id, g.location_status) == ("Mumbai City", None, "VERIFIED")
        assert g.department_id == "D001"
    mine = [i for i in c.get("/api/review-queue").json() if i["grievance_id"] == body["grievance_id"]]
    assert [i["kind"] for i in mine] == ["unidentified"] and "Mumbai City" in mine[0]["reason"]
    assert body["status"] == "HUMAN_REVIEW"


def test_emergency_pins_to_top_of_queue_and_alerts(make_client):
    c, _ = make_client("C001")
    d1 = c.post("/api/intake/draft", json={"session_id": "s-norm", "text": "Potholes near Loha bus stand"}).json()
    g1 = c.post("/api/grievances", json={"draft_id": d1["draft_id"], "confirm": True}).json()["grievance_id"]

    d2 = c.post("/api/intake/draft", json={"session_id": "s-emg", "text": "Bleeding feet from broken glass near Loha bus stand"}).json()
    assert d2["emergency"] is True
    g2 = c.post("/api/grievances", json={"draft_id": d2["draft_id"], "confirm": True}).json()["grievance_id"]

    q = c.get("/api/grievances").json()
    assert q[0]["grievance_id"] == g2
    assert q[0]["emergency"] is True
    assert q[0]["category_name"] and q[0]["department_name"] and q[0]["policy_summary"]
    assert q[1]["grievance_id"] == g1

    alerts = c.get("/api/alerts").json()
    assert alerts[0]["kind"] == "emergency"
    assert "108/112" in alerts[0]["message"]


def test_queue_returns_priority_score_and_category_minimum_tooltip(make_client):
    c, _ = make_client("C001")
    d = c.post("/api/intake/draft", json={"session_id": "s-pri", "text": "Potholes near Loha bus stand"}).json()
    gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).json()["grievance_id"]
    row = next(r for r in c.get("/api/grievances").json() if r["grievance_id"] == gid)
    assert row["priority"] == "HIGH"
    assert isinstance(row["priority_score"], float)
    assert row["priority_score"] < 0.6
    assert row["priority_floor_reason"] == "level = category minimum HIGH"


def test_citizens_never_receive_the_urgency_or_priority(make_client):
    c, _ = make_client("C001")
    anyone = {"Authorization": ""}
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "potholes on the road in Loha", "language": "en"}, headers=anyone).json()
    assert "urgency" not in d
    gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}, headers=anyone).json()["grievance_id"]
    seen = c.get(f"/api/grievances/{gid}", headers=anyone).json()
    assert seen["priority"] is None and seen["priority_score"] is None and seen["status"]
    officer = c.get(f"/api/grievances/{gid}").json()
    assert officer["priority"] and officer["priority_score"]["label"] == "recommendation"


def test_a_location_becomes_a_taluka_and_is_not_kept(make_client, caplog):
    import logging
    from sqlmodel import Session, select
    from app.db.models import Draft
    caplog.set_level(logging.DEBUG)
    c, _ = make_client("C001", taluka=None)
    r = c.post("/api/intake/draft", json={"session_id": "s", "text": "potholes on our road", "language": "en", "lat": 18.9612, "lon": 77.1418}).json()
    assert r["location"]["taluka"] == "Loha" and r["place_from_device"]
    with Session(c.app.state.engine) as db:
        kept = " ".join(d.payload_json for d in db.exec(select(Draft)))
    assert "18.96" not in kept + str(r) and "18.96" not in caplog.text  # RULE-6


def test_a_location_outside_the_world_is_refused(make_client):
    c, _ = make_client("C001")
    assert c.post("/api/intake/draft", json={"session_id": "s", "text": "potholes", "lat": 200, "lon": 77}).status_code == 422


def _open_draft(c, session="s1"):
    d = c.post("/api/intake/draft", json={"session_id": session, "text": "the street light is broken in Loha", "language": "en"}).json()
    return {"draft_id": d["draft_id"], "session_id": session, "age_h": 1}


def _match(c, *drafts, text="my call was cut, it was the street light in Loha"):
    return c.post("/api/intake/match", json={"text": text, "drafts": list(drafts)}).json()


def test_an_open_draft_is_found_by_what_the_citizen_says_and_only_with_its_own_session(make_client):
    c, _ = make_client(None)
    c, app = make_client(_plain(c))
    mine = _open_draft(c)
    assert _match(c, mine) == {"status": "match", "draft_id": mine["draft_id"], "language": "en"}
    assert _match(c, mine | {"session_id": "somebody-else"})["draft_id"] is None
    assert _match(c, mine, text="")["status"] == "unclear"
    assert _match(c, mine, text="street light wali complaint adhuri reh gayi")["status"] == "match"  # "adhuri" is not Mahur
    assert c.post("/api/grievances", json={"draft_id": mine["draft_id"], "confirm": True}).status_code == 201
    assert _match(c, mine)["status"] == "none"  # registered: nothing to continue


def test_a_sensitive_draft_is_never_found(make_client):
    c, _ = make_client(None)
    c, app = make_client(_sensitive(c))
    assert _match(c, _open_draft(c))["draft_id"] is None


def test_without_the_model_nothing_is_guessed(make_client):
    c, _ = make_client(None)
    c, app = make_client(_plain(c))
    mine = _open_draft(c)

    def away(*a, **k):
        raise LLMError("away")
    app.state.llm.structured = away
    assert _match(c, mine, text="the drain is blocked")["status"] == "unavailable"
    assert _match(c, mine)["draft_id"] == mine["draft_id"]  # the citizen's own words are enough
