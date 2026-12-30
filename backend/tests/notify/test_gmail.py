"""Mail through a Gmail account: the same messages, for those who have no domain at Resend."""
import json
import smtplib

import httpx
import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Alert, CaseReport
from app.notify import gmail
from app.notify.case_report import Reporter, get_reporter, retry_failed, send_due
from app.notify.emergency import get_mailer
from tests.api.test_closure_flow import ctx  # noqa: F401
from tests.notify.test_case_report import _close, mail  # noqa: F401

WAY = {"gmail_address": "office@gmail.com", "gmail_app_password": "abcd efgh ijkl mnop"}


@pytest.fixture
def box(monkeypatch):
    sent, state = [], {"error": None}

    class Server:
        def __init__(self, host, port, **kw):
            assert (host, port) == ("smtp.gmail.com", 465)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            if state["error"]:
                raise state["error"]
            assert (user, password) == ("office@gmail.com", "abcdefghijklmnop")  # Google shows it with spaces

        def send_message(self, m):
            sent.append(m)
    monkeypatch.setattr(gmail.smtplib, "SMTP_SSL", Server)
    return sent, state


def settings(**kw):
    return Settings(_env_file=None, hmac_secret="t", **{**WAY, **kw})


def test_the_report_goes_to_the_supervisor_and_the_sub_head_with_its_photos(box):
    sent, _ = box
    r = get_reporter(settings(case_report_email="sub@example.org", supervisor_email="boss@example.org", officer_email="sub@example.org"))
    assert r.send("key", "Case NS-1 closed", "Number: NS-1", "<h1>Report</h1><img src='cid:after-1'>", [{"filename": "after-1.png", "content_id": "after-1", "content": "aGVsbG8="}, {"filename": "full.txt", "content": "aGVsbG8="}])
    [m] = sent
    assert m["To"] == "sub@example.org, boss@example.org" and "office@gmail.com" in m["From"] and m["Subject"] == "Case NS-1 closed"
    assert "Number: NS-1" in m.get_body(("plain",)).get_content() and "<h1" in m.get_body(("html",)).get_content()
    [photo] = [p for p in m.walk() if p.get_filename() == "after-1.png"]
    assert photo["Content-ID"] == "<after-1>" and photo.get_content() == b"hello" and photo.get_content_disposition() == "inline"
    assert [a.get_filename() for a in m.iter_attachments()] == ["full.txt"]


def test_gmail_comes_before_resend_and_neither_means_no_mail(box):
    sent, _ = box
    m = get_mailer(settings(resend_api_key="k", emergency_police_email="police@example.org"))
    assert m.send("Subject", "Text") == ["police"] and len(sent) == 1
    assert get_mailer(settings(gmail_address=None, emergency_police_email="police@example.org")) is None
    assert get_reporter(settings()) is None  # nobody to write to


@pytest.mark.parametrize("error", [smtplib.SMTPAuthenticationError(535, b"bad"), OSError("no network")])
def test_a_refusal_is_a_failed_mail_and_never_shows_the_password(box, caplog, error):
    sent, state = box
    state["error"] = error
    r = get_reporter(settings(supervisor_email="boss@example.org"))
    assert r.send("key", "S", "x", "<p>x</p>", []) is False and sent == []
    assert "efgh" not in caplog.text and "boss@" not in caplog.text


def test_supervisors_are_told_when_a_report_cannot_be_sent_and_a_restart_tries_again(mail):  # noqa: F811
    c, app, got, answer = mail
    answer["status"] = 403
    _close(c, app)
    for _ in range(4):
        send_due(app)
    with Session(app.state.engine) as s:
        assert [a.kind for a in s.exec(select(Alert).where(Alert.kind == "report_failed"))] == ["report_failed"]
    app.state.reporter = Reporter("k", "a@b.dev", ["boss@example.org"], httpx.MockTransport(lambda r: got.append((json.loads(r.content), "")) or httpx.Response(200)))
    assert send_due(app) == 0  # given up
    retry_failed(app.state.engine)
    assert send_due(app) == 1 and send_due(app) == 0
    retry_failed(app.state.engine)
    assert send_due(app) == 0  # what went out is never sent twice
    with Session(app.state.engine) as s:
        assert s.exec(select(CaseReport)).one().sent
