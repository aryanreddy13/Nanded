"""Call Me Now: Sarvam rings the citizen's own phone. Every test talks to a stand-in; no call is ever made."""
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app.callback import ACTIVE_S, CALLS_IN_ALL, CALLS_PER_PHONE, COOLDOWN_S, RETRY_S, CallbackService
from app.citizen_auth import make_citizen_token
from app.config import Settings
from app.llm.fake import FakeLLM
from app.main import create_app

PHONE, KEY = "9876543210", "sk-test-not-real-123456"
CONFIG = {"orgId": "org-1", "workspaceId": "ws-1", "appId": "AGENT-1", "apiKey": KEY,
          "connectionId": "conn-1", "agentPhoneNumber": "+918064278961", "appVersion": 18, "outboundEnabled": True}


class Sarvam:
    """Stands in for Sarvam: `answer` is what it says to a request for a call, `attempts` what it knows of the calls."""

    def __init__(self):
        self.calls, self.lookups, self.answer, self.attempts = [], 0, httpx.Response(200, json={"attempt_id": "att-1"}), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == KEY
        if request.method == "GET":
            self.lookups += 1
            return httpx.Response(200, json={"items": self.attempts})
        self.calls.append((str(request.url), json.loads(request.content)))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def sarvam():
    return Sarvam()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def service(tmp_path, sarvam, clock):
    (tmp_path / "private.json").write_text(json.dumps(CONFIG), encoding="utf-8")
    return CallbackService(tmp_path / "private.json", tmp_path / "calls.json", httpx.MockTransport(sarvam), clock)


@pytest.fixture
def client(service):
    app = create_app(Settings(database_url="sqlite://", _env_file=None), llm=FakeLLM({}))
    app.state.callback = service
    with TestClient(app) as c:
        yield c


def ask(client, phone=PHONE, login=PHONE, **over):
    headers = {"Authorization": f"Bearer {make_citizen_token(login, client.app.state.settings.hmac_secret)[0]}"} if login else {}
    return client.post("/voice/callback/request", json={"phone": phone, "consent": True, **over}, headers=headers)


@pytest.mark.parametrize("typed", [PHONE, "+91 98765 43210", "09876543210", "९८७६५४३२१०"])
def test_the_request_follows_the_official_schema(client, sarvam, typed):
    r = ask(client, typed)
    assert r.status_code == 200 and r.json()["state"] == "requested" and r.json()["attempt_id"] == "att-1"
    url, body = sarvam.calls[0]
    assert url == "https://apps.sarvam.ai/api/outbounds/v1/orgs/org-1/workspaces/ws-1/outbounds"
    assert body == {"app_config": {"app_id": "AGENT-1", "app_version": 18,
                                   "connection_config": {"connection_id": "conn-1", "agent_phone_number": "+918064278961"}},
                    "user_config": {"user_phone_number": "+919876543210"}}
    assert type(body["app_config"]["app_version"]) is int


def test_only_the_number_of_the_login_is_called(client, sarvam):
    assert ask(client, login=None).status_code == 401
    assert ask(client, "9876543211").status_code == 403
    assert ask(client, login="0000000000").status_code == 403  # the demo login owns no phone
    assert client.post("/voice/callback/request", json={"phone": PHONE, "consent": True}, headers={"Authorization": "Bearer a.b"}).status_code == 401
    assert sarvam.calls == []


@pytest.mark.parametrize("phone", ["12345", "5876543210", "+14155550123", "98765432101", ""])
def test_only_indian_mobile_numbers(client, sarvam, phone):
    assert ask(client, phone).status_code == 422
    assert sarvam.calls == []


@pytest.mark.parametrize("consent", [False, None, "true", 1])
def test_consent_must_be_given_in_so_many_words(client, sarvam, consent):
    assert ask(client, consent=consent).status_code == 422
    assert sarvam.calls == []


def test_a_second_click_places_no_second_call(client, sarvam, clock):
    ask(client)
    again = ask(client)
    assert again.status_code == 409 and again.json()["detail"]["reason"] == "active"
    assert again.json()["detail"]["retry_after_s"] > 0
    assert len(sarvam.calls) == 1


def test_a_finished_call_still_waits_for_the_cooldown(client, sarvam, clock):
    ask(client)
    sarvam.attempts = [{"attempt_id": "att-1", "connectivity_status": "connected", "end_datetime": "2027-01-15T08:01:00", "duration_in_seconds": 42.0, "user_contact": "+919876543210"}]
    clock.now += COOLDOWN_S - 10
    r = ask(client)
    assert r.status_code == 429 and r.json()["detail"] == {"reason": "cooldown", "retry_after_s": 10}
    assert r.headers["retry-after"] == "10"
    clock.now += 11
    assert ask(client).status_code == 200


def test_a_call_without_a_known_end_stays_the_only_one_for_a_while(client, sarvam, clock):
    ask(client)
    clock.now += COOLDOWN_S + 1
    assert ask(client).json()["detail"]["reason"] == "active"
    clock.now += ACTIVE_S
    assert ask(client).status_code == 200


def test_calls_a_day_are_limited_for_one_phone_and_for_all(client, sarvam, clock):
    for _ in range(CALLS_PER_PHONE):
        assert ask(client).status_code == 200
        clock.now += ACTIVE_S + 1
    assert ask(client).json()["detail"]["reason"] == "limit"
    for n in range(CALLS_IN_ALL - CALLS_PER_PHONE):
        phone = str(9000000000 + n)
        assert ask(client, phone, phone).status_code == 200
    assert ask(client, "9111111111", "9111111111").json()["detail"]["reason"] == "limit"
    assert len(sarvam.calls) == CALLS_IN_ALL


@pytest.mark.parametrize("answer", [httpx.ReadTimeout("late"), httpx.Response(500), httpx.Response(200, json={}), httpx.Response(200, text="?")])
def test_an_uncertain_answer_is_never_tried_again(client, sarvam, clock, answer):
    """The phone may be ringing already: a second try could ring it, and cost, twice."""
    sarvam.answer = answer
    r = ask(client)
    assert r.status_code == 502 and r.json()["detail"]["reason"] == "uncertain"
    sarvam.answer = httpx.Response(200, json={"attempt_id": "att-2"})
    clock.now += RETRY_S + 1
    assert ask(client).json()["detail"]["reason"] == "active"
    assert len(sarvam.calls) == 1


@pytest.mark.parametrize("answer,reason,status", [(httpx.Response(401), "refused", 401), (httpx.Response(422, json={"detail": [{"msg": f"bad +91{PHONE}"}]}), "refused", 422), (httpx.ConnectError("no"), "unreachable", None)])
def test_a_refusal_is_told_with_its_real_status_and_may_be_tried_later(client, sarvam, clock, answer, reason, status):
    sarvam.answer = answer
    r = ask(client)
    assert r.status_code == 502 and r.json()["detail"] == {"reason": reason, "sarvam_status": status, "retry_after_s": RETRY_S}
    assert ask(client).json()["detail"]["reason"] == "cooldown"
    sarvam.answer = httpx.Response(200, json={"attempt_id": "att-2"})
    clock.now += RETRY_S + 1
    assert ask(client).status_code == 200


def test_a_restart_forgets_no_call(client, service, sarvam, clock):
    ask(client)
    client.app.state.callback = CallbackService(service.config_path, service.store_path, httpx.MockTransport(sarvam), clock)
    assert ask(client).status_code == 409


def test_no_call_when_it_cannot_be_remembered(client, service, sarvam, tmp_path):
    service.store_path = tmp_path  # a folder, not a file
    assert ask(client).status_code == 503
    assert sarvam.calls == []


def test_states_come_only_from_sarvam(client, sarvam, clock):
    login = {"Authorization": f"Bearer {make_citizen_token(PHONE, client.app.state.settings.hmac_secret)[0]}"}
    see = lambda: client.get("/voice/callback/mine", headers=login).json()  # noqa: E731
    assert see() == {"state": "none"}
    ask(client)
    assert see()["state"] == "requested"
    sarvam.attempts = [{"attempt_id": "att-1", "connectivity_status": "no_answer", "user_contact": "+919876543210"}]
    assert see()["state"] == "requested" and sarvam.lookups == 1  # asked at most now and then
    clock.now += 60
    assert see()["state"] == "no_answer"
    assert "9876543210" not in json.dumps(see())
    assert client.get("/voice/callback/mine").status_code == 401


def test_nothing_secret_is_shown_kept_or_logged(client, service, sarvam, caplog):
    caplog.set_level(logging.DEBUG)
    sarvam.answer = httpx.Response(401, json={"detail": f"{KEY} +91{PHONE}"})
    texts = [ask(client).text, client.get("/voice/callback/info").text, service.store_path.read_text(), caplog.text]
    for text in texts:
        assert KEY not in text and PHONE not in text


@pytest.mark.parametrize("change", [{"connectionId": ""}, {"appVersion": "18"}, {"appVersion": None}, {"outboundEnabled": False}, {"apiKey": ""}, {"agentPhoneNumber": "123"}])
def test_an_unfinished_setup_turns_it_off(client, service, sarvam, change):
    service.config_path.write_text(json.dumps({**CONFIG, **change}), encoding="utf-8")
    assert client.get("/voice/callback/info").json()["enabled"] is False
    assert ask(client).status_code == 503
    assert sarvam.calls == []


def test_whatsapp_is_off_until_number_and_switch_are_set(client, service):
    assert client.get("/voice/callback/info").json() == {"enabled": True, "whatsapp": None}
    service.config_path.write_text(json.dumps({**CONFIG, "whatsappNumber": "+919999999999"}), encoding="utf-8")
    assert client.get("/voice/callback/info").json()["whatsapp"] is None
    service.config_path.write_text(json.dumps({**CONFIG, "whatsappNumber": "+919999999999", "whatsappEnabled": True}), encoding="utf-8")
    assert client.get("/voice/callback/info").json()["whatsapp"] == "+919999999999"


def test_the_demo_login_is_told_that_it_has_no_number_and_nobody_is_rung(tmp_path, sarvam, service):
    app = create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'demo.db').as_posix()}", hmac_secret="t", llm_provider="fake", domain="district", demo_mode=True, _env_file=None), seed=True, llm=FakeLLM({}))
    app.state.callback = service
    with TestClient(app) as c:
        token = c.post("/api/auth/citizen/demo").json()["token"]
        r = c.post("/voice/callback/request", json={"phone": PHONE, "consent": True}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403 and r.json()["detail"] == {"reason": "demo"} and not sarvam.calls
