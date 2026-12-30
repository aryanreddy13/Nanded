"""A citizen proves a phone number with a code from Twilio; from then on the case is theirs without typing it again."""
import base64
import logging
import time
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.citizen_auth import TwilioVerify, make_citizen_token, make_closing_pass, read_citizen_token
from app.config import Settings
from app.db.models import Alert, Grievance, GrievanceStatus, OutboxMessage
from app.llm.fake import FakeLLM
from app.main import create_app
from app.privacy.identity import hmac_identity
from tests.api.test_case_lifecycle import add
from tests.auth import auth

PHONE, CODE = "9876543210", "482913"


class Twilio:
    """Stands in for Twilio Verify: remembers the code it "sent" to each number."""

    def __init__(self):
        self.sent, self.calls, self.fail = {}, [], None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.calls.append((request.url.path, form, request.headers["authorization"]))
        if self.fail:
            return httpx.Response(self.fail[0], json={"code": self.fail[1], "message": f"about {form['To']}"})
        if request.url.path.endswith("/Verifications"):
            self.sent[form["To"]] = CODE
            return httpx.Response(201, json={"status": "pending"})
        if form["To"] not in self.sent:
            return httpx.Response(404, json={"code": 20404, "message": "not found"})
        if self.sent[form["To"]] != form["Code"]:
            return httpx.Response(200, json={"status": "pending"})
        del self.sent[form["To"]]  # a code works once
        return httpx.Response(200, json={"status": "approved"})


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'c.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM({}))
    app.state.twilio = Twilio()
    app.state.verifier = TwilioVerify("AC1", "secret", "VA1", httpx.MockTransport(app.state.twilio))
    with TestClient(app) as c:
        yield c, app


def login(c, phone=PHONE) -> dict:
    assert c.post("/api/auth/citizen/code", json={"phone": phone}).status_code == 202
    r = c.post("/api/auth/citizen", json={"phone": phone, "code": CODE})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_the_right_code_logs_in_and_hides_the_number(ctx):
    c, app = ctx
    assert c.post("/api/auth/citizen/code", json={"phone": "+91 98765 43210"}).status_code == 202
    path, form, basic = app.state.twilio.calls[0]
    assert path == "/v2/Services/VA1/Verifications" and form == {"To": f"+91{PHONE}", "Channel": "sms"}
    assert base64.b64decode(basic.split()[1]) == b"AC1:secret"
    r = c.post("/api/auth/citizen", json={"phone": PHONE, "code": CODE})
    assert r.status_code == 200 and PHONE not in r.text
    assert read_citizen_token(r.json()["token"], "t") == hmac_identity(PHONE, "t")


def test_any_other_code_is_refused_and_a_code_works_once(ctx):
    c, _ = ctx
    c.post("/api/auth/citizen/code", json={"phone": PHONE})
    assert c.post("/api/auth/citizen", json={"phone": PHONE, "code": "000000"}).status_code == 401
    assert c.post("/api/auth/citizen", json={"phone": "9123456789", "code": CODE}).status_code == 410  # nothing sent there
    assert c.post("/api/auth/citizen", json={"phone": PHONE, "code": CODE}).status_code == 200
    assert c.post("/api/auth/citizen", json={"phone": PHONE, "code": CODE}).status_code == 410


@pytest.mark.parametrize("body", [{"phone": "12345"}, {"phone": "+15550001111"}, {"phone": ""}])
def test_only_indian_mobile_numbers_are_texted(ctx, body):
    c, app = ctx
    assert c.post("/api/auth/citizen/code", json=body).status_code == 422 and not app.state.twilio.calls


def test_codes_are_not_sent_or_guessed_without_end(ctx):
    c, app = ctx
    assert c.post("/api/auth/citizen/code", json={"phone": PHONE}).status_code == 202
    assert c.post("/api/auth/citizen/code", json={"phone": PHONE}).status_code == 429  # at once again
    others = [c.post("/api/auth/citizen/code", json={"phone": f"98765432{n:02d}"}).status_code for n in range(20, 40)]
    assert others.count(202) == 14 and others[-1] == 429  # one computer, many numbers
    tries = [c.post("/api/auth/citizen", json={"phone": PHONE, "code": f"{n:06d}"}).status_code for n in range(12)]
    assert tries == [401] * 10 + [429] * 2


@pytest.mark.parametrize("answer,status", [((400, 21608), 403), ((429, 60203), 429), ((401, 20003), 503), ((500, None), 503)])
def test_a_refusal_by_twilio_is_explained_without_the_number(ctx, answer, status, caplog):
    c, app = ctx
    app.state.twilio.fail = answer
    with caplog.at_level(logging.DEBUG, logger="nyaya.citizen_login"):
        r = c.post("/api/auth/citizen/code", json={"phone": PHONE})
    assert r.status_code == status and r.json()["detail"]["twilio_code"] == answer[1]
    assert PHONE not in r.text and PHONE not in caplog.text


def test_the_demo_login_exists_only_in_demo_mode_and_is_nobody_real(ctx):
    c, app = ctx
    assert c.post("/api/auth/citizen/demo").status_code == 404
    app.state.settings.demo_mode = True
    assert c.get("/api/auth/citizen/config").json()["demo"] is True
    me = {"Authorization": f"Bearer {c.post('/api/auth/citizen/demo').json()['token']}"}
    _case(app, GrievanceStatus.PROVISIONALLY_CLOSED)
    assert c.post("/api/grievances/NS-000001/confirm", json={}, headers=me).status_code == 403
    assert c.get("/api/grievances", headers=me).status_code == 401
    assert c.post("/api/auth/citizen/code", json={"phone": "0000000000"}).status_code == 422


def test_login_is_off_until_twilio_is_set_up(ctx):
    c, app = ctx
    assert c.get("/api/auth/citizen/config").json() == {"enabled": True, "demo": False}
    app.state.verifier = None
    assert c.get("/api/auth/citizen/config").json() == {"enabled": False, "demo": False}
    assert c.post("/api/auth/citizen/code", json={"phone": PHONE}).status_code == 503
    assert c.post("/api/auth/citizen", json={"phone": PHONE, "code": CODE}).status_code == 503


def test_an_expired_or_edited_token_and_an_officer_token_are_not_a_citizen():
    token, _ = make_citizen_token(PHONE, "t", now=time.time() - 9 * 3600)
    assert read_citizen_token(token, "t") is None
    good, _ = make_citizen_token(PHONE, "t")
    assert read_citizen_token(good[:-2] + "xx", "t") is None and read_citizen_token(good, "other") is None
    assert read_citizen_token(auth("D001-O1")["Authorization"].split()[1], "t") is None


def _case(app, status=GrievanceStatus.ASSIGNED, officer="D001-O2", phone=PHONE):
    add(app, status=status, officer=officer)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.citizen_hmac = hmac_identity(phone, "t")
        s.add(g)
        s.commit()


def test_a_citizen_token_never_opens_staff_pages(ctx):
    c, app = ctx
    me = login(c)
    assert c.get("/api/grievances", headers=me).status_code == 401
    assert c.get("/api/review-queue", headers=me).status_code == 401


@pytest.fixture
def quick(monkeypatch):
    """Lets one number ask for a second code at once (login, then closing)."""
    monkeypatch.setattr("app.citizen_auth.SEND_GAP_S", 0.0)


URL = "/api/grievances/NS-000001/confirm"


def test_closing_a_case_needs_the_code_sent_to_the_citizens_own_phone(ctx, quick):
    c, app = ctx
    _case(app, GrievanceStatus.PROVISIONALLY_CLOSED)
    other, me = login(c, "9123456789"), login(c)
    assert c.post(f"{URL}/code", json={"phone": "9123456789"}, headers=other).status_code == 403
    assert c.post(f"{URL}/code", json={"phone": "9123456789"}, headers=me).status_code == 403  # my case, not that number
    no = f"{URL[:-8]}/dispute"
    assert c.post(URL, json={"phone": PHONE}, headers=me).status_code == 428
    assert c.post(no, json={"phone": PHONE, "reason": "still broken"}, headers=me).status_code == 428  # refusing needs it as well
    assert c.post(f"{URL}/code", json={"phone": PHONE}, headers=me).json() == {"needed": True}
    assert c.post(f"{URL}/verify", json={"phone": PHONE, "otp": "000000"}, headers=me).status_code == 401
    with Session(app.state.engine) as s:
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.PROVISIONALLY_CLOSED
    ok = verified(c, me)
    assert c.post(URL, json={"phone": PHONE, "verified": ok[:-2] + "xx"}, headers=me).status_code == 428
    assert c.post(URL, json={"phone": PHONE, "verified": ok}, headers=me).json()["status"] == "CLOSED"


def verified(c, me, gid="NS-000001", code=True, **proof):
    proof = proof or {"phone": PHONE}
    if code:
        assert c.post(f"/api/grievances/{gid}/confirm/code", json=proof, headers=me).json() == {"needed": True}
    r = c.post(f"/api/grievances/{gid}/confirm/verify", json={**proof, "otp": CODE}, headers=me)
    assert r.status_code == 200, r.text
    return r.json()["verified"]


def test_a_verified_citizen_can_refuse_the_work_and_the_proof_is_for_this_case_and_a_short_time(ctx, quick, monkeypatch):
    c, app = ctx
    _case(app, GrievanceStatus.PROVISIONALLY_CLOSED)
    me = login(c)
    ok = verified(c, me)
    other = make_closing_pass("NS-000002", "t")
    old = make_closing_pass("NS-000001", "t", now=time.time() - 3600)
    for bad in (other, old, me["Authorization"].split()[1], ""):
        assert c.post(f"{URL[:-8]}/dispute", json={"reason": "still broken", "verified": bad}, headers=me).status_code == 428
    assert c.post(f"{URL[:-8]}/dispute", json={"reason": "still broken", "verified": ok}).status_code == 403  # nor is it enough alone
    assert c.post(f"{URL[:-8]}/dispute", json={"reason": "still broken", "verified": ok}, headers=me).json()["status"] == "REOPENED"


def test_a_confidential_case_needs_its_private_code_and_a_phone_code(ctx, quick):
    import hashlib

    c, app = ctx
    _case(app, GrievanceStatus.PROVISIONALLY_CLOSED)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.sensitive, g.identity_hiding, g.citizen_hmac, g.shield_token_hash = True, True, None, hashlib.sha256(b"private-1").hexdigest()
        s.add(g)
        s.commit()
    me = login(c)
    assert c.post(f"{URL}/code", json={"phone": PHONE}, headers=me).status_code == 403  # a phone alone does not say whose case it is
    assert c.post(f"{URL}/code", json={"phone": PHONE, "case_token": "private-1"}, headers=me).status_code == 202
    assert c.post(f"{URL}/verify", json={"phone": PHONE, "otp": CODE}, headers=me).status_code == 403
    ok = verified(c, me, code=False, phone=PHONE, case_token="private-1")
    assert c.post(URL, json={"verified": ok}, headers=me).status_code == 403
    assert c.post(URL, json={"case_token": "private-1", "verified": ok}, headers=me).json()["status"] == "CLOSED"
    with Session(app.state.engine) as s:
        assert s.get(Grievance, "NS-000001").citizen_hmac is None  # still linked to nobody


def test_a_demo_citizen_verifies_with_a_real_phone_too(ctx):
    c, app = ctx
    app.state.settings.demo_mode = True
    _case(app, GrievanceStatus.PROVISIONALLY_CLOSED, phone="0000000000")
    me = {"Authorization": f"Bearer {c.post('/api/auth/citizen/demo').json()['token']}"}
    assert c.post(f"{URL}/code", json={}, headers=me).status_code == 422  # the demo login knows no number
    assert c.post(URL, json={}, headers=me).status_code == 428
    ok = verified(c, me)
    assert c.post(URL, json={"verified": ok}, headers=me).json()["status"] == "CLOSED"


def test_a_reminder_reaches_the_officer_once_a_day(ctx):
    c, app = ctx
    _case(app)
    me = login(c)
    url = "/api/grievances/NS-000001/remind"
    assert c.post(url, json={}).status_code == 403
    assert c.post(url, json={}, headers=me).status_code == 201
    assert c.post(url, json={}, headers=me).status_code == 429
    with Session(app.state.engine) as s:
        assert [a.kind for a in s.exec(select(Alert))] == ["citizen_reminder"]
        sent = s.exec(select(OutboxMessage).where(OutboxMessage.template == "citizen_reminder")).one()
        assert sent.recipient_ref == "officer:D001-O2" and PHONE not in sent.body_redacted
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.ASSIGNED


def test_a_closed_case_takes_no_reminder(ctx):
    c, app = ctx
    _case(app, GrievanceStatus.CLOSED)
    assert c.post("/api/grievances/NS-000001/remind", json={}, headers=login(c)).status_code == 409


def test_a_complaint_without_a_category_still_gets_a_way_to_confirm(ctx, quick):
    """Its category is unknown, so no identity is stored; the private code is the citizen's proof instead."""
    from app.db.models import Draft

    c, app = ctx
    me = login(c)
    d = c.post("/api/intake/draft", json={"session_id": "u", "text": "Something is wrong here in Loha", "language": "en"}).json()
    with Session(app.state.engine) as s:
        row = s.get(Draft, d["draft_id"])
        import json
        p = {**json.loads(row.payload_json), "category_suggestion": None, "ready_to_confirm": True}
        p["location"] = {**p["location"], "taluka": "Loha"}
        row.payload_json = json.dumps(p)
        s.add(row)
        s.commit()
    out = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}, headers=me).json()
    gid, code = out["grievance_id"], out["case_token"]
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        assert g.category_id is None and g.citizen_hmac is None and code not in g.shield_token_hash
        g.category_id, g.department_id, g.officer_id, g.status = "C001", "D001", "D001-O2", GrievanceStatus.PROVISIONALLY_CLOSED
        s.add(g)
        s.commit()
    assert c.get(f"/api/grievances/{gid}").json()["needs_code"] is True
    assert c.post(f"/api/grievances/{gid}/confirm", json={"case_token": "wrong", "phone": PHONE}, headers=me).status_code == 403
    mine = {"case_token": code, "phone": PHONE}
    ok = verified(c, me, gid, **mine)
    assert c.post(f"/api/grievances/{gid}/confirm", json={**mine, "verified": ok}, headers=me).json()["status"] == "CLOSED"
