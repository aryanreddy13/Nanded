"""Closing a case emails one full report; a confidential case keeps its secrets in the console."""
import base64
import json

import httpx
import pytest
from sqlmodel import Session, select

from app.db.models import CaseReport, Grievance, LedgerEntry
from app.notify.case_report import Reporter, get_reporter, send_due
from tests.api.test_closure_flow import PHONE, add, ctx, report  # noqa: F401
from tests.auth import ANON


@pytest.fixture
def mail(ctx):  # noqa: F811
    c, app = ctx
    got = []
    answer = {"status": 200}
    app.state.reporter = Reporter("k", "Nyaya <a@b.dev>", "boss@example.org", httpx.MockTransport(
        lambda r: got.append((json.loads(r.content), r.headers["idempotency-key"])) or httpx.Response(answer["status"], json={})))
    return c, app, got, answer


def record(m):
    return base64.b64decode(m["attachments"][-1]["content"]).decode("utf-8")


def _close(c, app, **case):
    import hashlib

    officer, loc = add(app, token_hash=hashlib.sha256(b"private-1").hexdigest() if case.get("sensitive") else None, **case)
    report(c, "NS-000001", officer, loc)
    for i in c.get("/api/review-queue?kind=closure").json():
        c.post(f"/api/review/{i['id']}/decision", json={"decision": "approve"})
    proof = {"case_token": "private-1"} if case.get("sensitive") else {"phone": PHONE}
    r = c.post("/api/grievances/NS-000001/confirm", json=proof, headers=ANON)
    assert r.status_code == 200, r.text
    return officer


def test_the_report_holds_the_whole_story_and_goes_out_once(mail):
    c, app, got, _ = mail
    officer = _close(c, app)
    assert send_due(app) == 0 and len(got) == 1
    m, _ = got[0]
    assert m["to"] == ["boss@example.org"] and "NS-000001" in m["subject"]
    for part in ("potholes", "Loha", officer, "Filled the potholes", "PROVISIONALLY_CLOSED to CLOSED", "SHA-256", "Deadline:", "CITIZEN_CONFIRM", "Submitted:"):
        assert part in record(m), part
    assert [a["filename"] for a in m["attachments"]] == ["after-1.png", "NS-000001-full-record.txt"]
    for body in (m["text"], m["html"]):  # the letter itself: plain words, nothing of the program
        for part in ("Approved by the citizen", "potholes", "Filled the potholes", "Loha", officer, "Met, ", "The citizen approved the work"):
            assert part in body, part
        for part in ("PROVISIONALLY_CLOSED", "CITIZEN_CONFIRM", "SHA-256", "AI_SYSTEM", "webhook"):
            assert part not in body, part
    assert "cid:after-1" in m["html"] and PHONE not in json.dumps(m) + record(m)
    with Session(app.state.engine) as s:
        assert any(json.loads(e.record_json)["decision"] == "REPORT_SENT" for e in s.exec(select(LedgerEntry)))
    assert c.get("/api/audit-logs/verify").json()["ok"]


def test_a_confidential_report_has_no_position_photo_or_unmasked_words(mail):
    c, app, got, _ = mail
    with Session(app.state.engine):
        pass
    officer, loc = None, None
    import tests.api.test_closure_flow as flow
    real = flow.add

    def private(app, **kw):
        out = real(app, **kw)
        with Session(app.state.engine) as s:
            g = s.get(Grievance, "NS-000001")
            g.description, g.lat, g.lon = "potholes call 9812345678", 19.123456, 77.654321
            s.add(g)
            s.commit()
        return out

    globals()["add"], keep = private, add
    try:
        _close(c, app, sensitive=True)
    finally:
        globals()["add"] = keep
    text = json.dumps(got[0][0]) + record(got[0][0])
    assert "confidential case" in got[0][0]["subject"] and len(got[0][0]["attachments"]) == 1 and "cid:" not in got[0][0]["html"]
    assert "9812345678" not in text and "19.123456" not in text and "private-1" not in text


def test_a_failed_report_never_blocks_closing_and_is_tried_three_times(mail):
    c, app, got, answer = mail
    answer["status"] = 403
    _close(c, app)
    assert c.get("/api/grievances/NS-000001").json()["status"] == "CLOSED"
    for _ in range(5):
        send_due(app)
    assert len(got) == 3 and len({k for _, k in got}) == 1
    with Session(app.state.engine) as s:
        assert s.exec(select(CaseReport)).one().tries == 3


def test_no_address_or_a_placeholder_means_no_report(ctx):  # noqa: F811
    st = ctx[1].state.settings
    assert get_reporter(st) is None
    for to in ("", "x@demo.invalid"):
        assert get_reporter(st.model_copy(update={"resend_api_key": "k", "case_report_email": to})) is None
    assert get_reporter(st.model_copy(update={"resend_api_key": "k", "case_report_email": "a@b.org"})) is not None


def test_what_people_wrote_cannot_change_the_letter(mail):
    c, app, got, _ = mail
    officer, loc = add(app)
    report(c, "NS-000001", officer, loc, text="Fixed <script>alert(1)</script> & cleaned")
    c.post("/api/grievances/NS-000001/dispute", json={"phone": PHONE, "reason": "<b>still</b> broken"}, headers=ANON)
    with Session(app.state.engine) as s:
        owner = s.get(Grievance, "NS-000001").officer_id
    report(c, "NS-000001", owner, loc, text="Fixed <script>alert(2)</script> & cleaned", data=b"\x89PNG\r\n\x1a\nother")
    assert c.post("/api/grievances/NS-000001/confirm", json={"phone": PHONE}, headers=ANON).status_code == 200
    page = got[0][0]["html"]
    assert "<script" not in page and "<b>still" not in page and "&lt;script&gt;" in page and "Refused before that" in page and "1 time" in page
