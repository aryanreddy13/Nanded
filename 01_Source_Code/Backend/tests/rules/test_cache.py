"""Redis, spoken to over a real socket. The database stays the authority whatever Redis says or fails to say."""
import json
import socket
import time

import pytest
from sqlmodel import Session

from app.config import Settings
from app.llm.fake import FakeLLM
from app.main import create_app
from app.rules.cache import CHANNEL, RedisCache
from tests.auth import staff_client
from tests.rules import real_redis
from tests.rules.redis_server import start_redis
from tests.rules.helpers import add_case, broken, case, files, send, SUPPLIED


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def redis_url():
    if real_redis.PROGRAM:
        real = real_redis.RealRedis(free_port())
        yield real.url
        real.stop()
        return
    url, server = start_redis()
    yield url
    server.shutdown()
    server.server_close()


def start(tmp_path, url):
    return create_app(Settings(database_url=f"sqlite:///{tmp_path / 'shared.db'}", hmac_secret="t", llm_provider="fake", redis_url=url), seed=True, llm=FakeLLM({}))


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_an_update_clears_the_cache_and_tells_the_other_process(tmp_path, redis_url):
    one, two = start(tmp_path, redis_url), start(tmp_path, redis_url)
    with staff_client(one) as c, staff_client(two) as c2:
        client = one.state.rules.cache.client
        assert until(lambda: client.pubsub_numsub(CHANNEL)[0][1] == 2)
        assert send(c, "apply", 2, files("V2")).json()["cache_told"] is True
        assert until(lambda: two.state.domain.policy_version == 2)  # by the event alone: no request was made there
        assert client.exists(RedisCache.key("district", 2)) and client.ttl(RedisCache.key("district", 2)) > 0
        send(c, "apply", 3, files("V3"))
        assert until(lambda: two.state.domain.policy_version == 3)
        assert not client.exists(RedisCache.key("district", 2))  # the outdated entry is gone
        entry = json.loads(client.get(RedisCache.key("district", 3)))
        assert entry["version"] == 3 and entry["digest"] == two.state.domain.policy_digest
        assert c2.get("/api/admin/policy").json()["cache"]["kind"] == "redis"


def test_a_rejected_update_does_not_touch_the_cache(tmp_path, redis_url):
    app = start(tmp_path, redis_url)
    with staff_client(app) as c:
        send(c, "apply", 2, files("V2"))
        client, before = app.state.rules.cache.client, app.state.rules.cache.counts["invalidations"]
        name = sorted(p.name for p in (SUPPLIED / "invalid_V3").glob("*.csv"))[0]
        assert send(c, "apply", 3, broken(name)).status_code == 422
        assert client.exists(RedisCache.key("district", 2)) and app.state.rules.cache.counts["invalidations"] == before


def test_without_the_event_the_next_request_still_sees_the_new_version(tmp_path, redis_url, monkeypatch):
    one, two = start(tmp_path, redis_url), start(tmp_path, redis_url)
    with staff_client(one) as c, staff_client(two) as c2:
        monkeypatch.setattr(one.state.rules.cache, "changed", lambda *a: False)  # Redis could not be told
        out = send(c, "apply", 2, files("V2")).json()
        assert out["result"] == "applied" and out["cache_told"] is False
        assert two.state.domain.policy_version == 1  # nobody told it
        assert c2.get("/api/admin/policy").json()["active"] == 2


def test_wrong_or_old_cache_entries_are_never_used(tmp_path, redis_url):
    one = start(tmp_path, redis_url)
    with staff_client(one) as c:
        send(c, "apply", 2, files("V2"))
        client, key = one.state.rules.cache.client, RedisCache.key("district", 2)
        good = json.loads(client.get(key))
        for bad in ("not json", json.dumps({**good, "version": 1}), json.dumps({**good, "digest": "0" * 64}),
                    json.dumps({**good, "files": {**good["files"], "local_rules.csv": "changed"}}), json.dumps([1])):
            client.set(key, bad)
            rule = one.state.rules.load(2, good["digest"]).rule("C001", "Nanded")
            assert (rule.responsible_department_id, rule.sla_days) == ("D021", 4)


def test_redis_going_away_costs_nothing_but_speed(tmp_path):
    app = start(tmp_path, f"redis://127.0.0.1:{free_port()}/0")  # nobody listens there
    with staff_client(app) as c:
        add_case(app)
        r = send(c, "apply", 2, files("V2"))
        assert r.status_code == 200 and r.json()["cache_told"] is False
        assert case(app).department_id == "D021" and c.get("/api/admin/policy").json()["active"] == 2


def test_contents_missing_from_the_database_are_an_error_not_old_rules(tmp_path):
    from app.db.models import ActivePolicy
    from app.rules.store import StalePolicy

    app = start(tmp_path, None)
    with staff_client(app):
        with Session(app.state.engine) as s:
            now = s.get(ActivePolicy, "district")
            now.version, now.digest = 7, "x" * 64
            s.add(now)
            s.commit()
        with pytest.raises(StalePolicy):
            app.state.rules.current()
