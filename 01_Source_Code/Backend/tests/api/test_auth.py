"""Officer login: hashed passwords, signed expiring tokens, roster-derived roles; staff data needs a login."""
import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.auth import hash_password, make_token, read_token, set_password, verify_password
from app.config import Settings
from app.db.models import OfficerCredential
from app.llm.fake import FakeLLM
from app.main import create_app

SUPERVISOR, FIELD = "SUPERVISOR", "D001"
PASSWORD = "correct horse battery"


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'auth.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        with Session(app.state.engine) as s:
            set_password(s, "district", SUPERVISOR, PASSWORD)
            set_password(s, "district", FIELD, PASSWORD)
            s.commit()
        yield c, app


def login(c, officer=SUPERVISOR, password=PASSWORD):
    return c.post("/api/auth/login", json={"officer_id": officer, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_working_token_and_role(ctx):
    c, _ = ctx
    r = login(c)
    assert r.status_code == 200, r.text
    assert r.json()["officer_id"] == SUPERVISOR and r.json()["level"] == 2 and r.json()["login_id"] == "D001"
    assert c.get("/api/grievances", headers=bearer(r.json()["token"])).status_code == 200


def test_small_letters_in_the_login_are_no_mistake(ctx):
    c, _ = ctx
    r = login(c, officer=" supervisor ")
    assert r.status_code == 200 and r.json()["officer_id"] == SUPERVISOR


def test_login_is_recorded_in_the_ledger(ctx):
    c, _ = ctx
    logs = c.get("/api/audit-logs", headers=bearer(login(c).json()["token"])).json()
    assert logs[-1]["record"]["user_id"] == SUPERVISOR and logs[-1]["record"]["decision"] == "LOGIN"


@pytest.mark.parametrize("officer,password", [(SUPERVISOR, "wrong"), ("D999", PASSWORD), ("D002", PASSWORD)])
def test_bad_login_gives_the_same_answer(ctx, officer, password):
    r = login(ctx[0], officer, password)  # wrong password, unknown department, department with no password set
    assert r.status_code == 401 and r.json()["detail"] == "wrong department or password"


def test_repeated_failures_are_throttled(ctx):
    c, _ = ctx
    for _ in range(5):
        assert login(c, password="wrong").status_code == 401
    assert login(c).status_code == 429


@pytest.mark.parametrize("path", [
    "/api/grievances", "/api/grievances/NS-000001/fcaw", "/api/review-queue", "/api/audit-logs", "/api/alerts",
    "/api/incidents", "/api/officers/workload", "/api/insights/bottlenecks", "/api/insights/hotspots",
    "/api/insights/root-causes", "/api/insights/silent-zones", "/api/insights/timeline",
])
def test_staff_data_needs_login(ctx, path):
    assert ctx[0].get(path).status_code == 401


@pytest.mark.parametrize("path", ["/health", "/api/categories", "/api/audit-logs/head", "/api/audit-logs/verify"])
def test_public_endpoints_stay_open(ctx, path):
    assert ctx[0].get(path).status_code == 200


def test_x_user_id_header_no_longer_authenticates(ctx):
    assert ctx[0].get("/api/grievances", headers={"X-User-Id": SUPERVISOR}).status_code == 401


def test_forged_expired_and_foreign_tokens_are_refused(ctx):
    c, _ = ctx
    good = make_token(SUPERVISOR, "district", "t")
    bad = [good[:-2] + ("AA" if good[-2:] != "AA" else "BB"), "junk", "a.b", "é.é", "",
           make_token(SUPERVISOR, "district", "other-secret"),
           make_token(SUPERVISOR, "district", "t", now=time.time() - 9 * 3600),
           make_token(SUPERVISOR, "college", "t"),  # another domain's roster
           make_token("D999", "district", "t")]  # no longer on the roster
    for token in bad:
        assert c.get("/api/grievances", headers={"Authorization": f"Bearer {token}".encode()}).status_code == 401, token
    assert read_token(good, "t")["sub"] == SUPERVISOR


@pytest.mark.parametrize("path,kw", [("/api/admin/config/switch", {"params": {"domain": "district"}}),
                                     ("/api/admin/watchdog/tick", {})])
def test_admin_actions_need_a_supervisor(ctx, path, kw):
    c, _ = ctx
    assert c.post(path, headers=bearer(make_token(FIELD, "district", "t")), **kw).status_code == 403
    assert c.post(path, headers=bearer(make_token(SUPERVISOR, "district", "t")), **kw).status_code == 200


def test_passwords_are_salted_hashes(ctx):
    _, app = ctx
    with Session(app.state.engine) as s:
        rows = s.exec(select(OfficerCredential)).all()
    assert len({r.password_hash for r in rows}) == 2 and all(PASSWORD not in r.password_hash for r in rows)
    assert verify_password(PASSWORD, hash_password(PASSWORD)) and not verify_password("no", hash_password(PASSWORD))


def test_short_password_refused(ctx):
    _, app = ctx
    with Session(app.state.engine) as s, pytest.raises(ValueError):
        set_password(s, "district", SUPERVISOR, "short")
