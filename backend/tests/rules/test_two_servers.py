"""Two independent server processes on one database, as behind a load balancer; with REDIS_SERVER also one real Redis."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, text

from app.privacy.identity import hmac_identity
from tests.auth import auth
from tests.rules import real_redis
from tests.rules.helpers import PHONE, ROOT, files

QUIET = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "RESEND_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "CASE_REPORT_EMAIL",
         "PAGERDUTY_ROUTING_KEY", "SUPERVISOR_EMAIL", "OFFICER_EMAIL", "EMERGENCY_AMBULANCE_EMAIL", "EMERGENCY_POLICE_EMAIL", "TWILIO_ACCOUNT_SID",
         "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID")
RUN = "import logging,sys,uvicorn;logging.basicConfig(level=logging.INFO);uvicorn.run('app.main:app',port=int(sys.argv[1]),log_level='warning')"
needs_redis = pytest.mark.skipif(not real_redis.PROGRAM, reason="REDIS_SERVER does not name a redis-server program")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, folder: Path, name: str, redis_url: str = ""):
        self.port, self.log = free_port(), folder / f"{name}.log"
        env = {**os.environ, **{k: "" for k in QUIET}, "DATABASE_URL": f"sqlite:///{(folder / 'shared.db').as_posix()}", "HMAC_SECRET": "t", "LLM_PROVIDER": "fake",
               "EMBEDDER": "hash", "VISION_PROVIDER": "off", "WATCHDOG_ENABLED": "false", "DEMO_MODE": "false", "DOMAIN": "district", "REDIS_URL": redis_url, "PYTHONUTF8": "1"}
        self.out = open(self.log, "w", encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, "-c", RUN, str(self.port)], cwd=ROOT / "backend", env=env, stdin=subprocess.DEVNULL, stdout=self.out, stderr=self.out)
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", headers=auth(), timeout=90)

    def ready(self) -> "Server":
        for _ in range(300):
            if self.process.poll() is not None:
                break
            try:
                if self.http.get("/health").status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.1)
        raise AssertionError(f"the server did not start: {self.said()[-1500:]}")

    def said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def apply(self, version: int, content: dict) -> httpx.Response:
        return self.http.post("/api/admin/policy/apply", data={"version": version}, files=[("files", (n, t.encode(), "text/csv")) for n, t in content.items()])

    def active(self) -> int:
        return self.http.get("/api/admin/policy").json()["active"]

    def rule(self) -> tuple[str, int]:
        """What this server would do with a pothole in Loha: read from the rules it works with."""
        v = self.http.get(f"/api/admin/policy/versions/{self.active()}").json()
        c = next(x for x in v["categories"] if x["category_id"] == "C001")
        return c["department"], c["sla_days"]

    def stop(self) -> None:
        self.process.kill()
        self.process.wait(10)
        self.out.close()
        self.http.close()


def variant(days: int) -> dict:
    """V4 with another general deadline for C001: as many further versions as a test needs."""
    f = files("V4")
    name = "grievance_category_master.csv"
    lines = f[name].split("\n")
    at = lines[0].split(",").index("sla_days")
    i = next(i for i, l in enumerate(lines) if l.startswith("C001,"))
    cells = lines[i].split(",")
    cells[at] = str(days)
    lines[i] = ",".join(cells)
    return {**f, name: "\n".join(lines)}


def until(check, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def pair(tmp_path):
    made = []

    def start(redis_url=""):
        made[:] = [Server(tmp_path, "one", redis_url), Server(tmp_path, "two", redis_url)]  # both at once, on an empty database
        return made[0].ready(), made[1].ready()

    yield start
    for m in made:
        m.stop()


@pytest.fixture
def sql(tmp_path):
    eng = create_engine(f"sqlite:///{(tmp_path / 'shared.db').as_posix()}", connect_args={"timeout": 30})

    def run(q, many=None, **p):
        with eng.begin() as conn:
            r = conn.execute(text(q), many if many is not None else p)
            return [tuple(x) for x in r] if r.returns_rows else None

    yield run
    eng.dispose()


def add_cases(sql, n: int, prefix="NS-8") -> list[str]:
    ids = [f"{prefix}{i:05d}" for i in range(n)]
    cols = {r[1]: r for r in sql("PRAGMA table_info(grievance)")}
    base = {"domain": "district", "category_id": "C001", "department_id": "D001", "description": "Pothole", "description_redacted": "Pothole", "language": "en", "taluka": "Nanded",
            "locality": "Main road", "priority": "MEDIUM", "status": "ASSIGNED", "officer_id": "D001-O2", "submitted_at": "2026-01-01 09:30:00.000000",
            "due_at": "2026-01-06 09:30:00.000000", "policy_version": 1, "sensitive": 0, "identity_hiding": 0, "emergency": 0, "urgency": "medium", "location_status": "VERIFIED"}
    for name, c in cols.items():  # whatever else may not be empty
        if c[3] and name not in base and name != "id":
            base[name] = 0 if "INT" in c[2] or "BOOL" in c[2] else ""
    keys = ["id", *base]
    sql(f"INSERT INTO grievance ({', '.join(keys)}) VALUES ({', '.join(':' + k for k in keys)})", many=[{"id": i, **base} for i in ids])
    return ids


def test_the_same_update_sent_to_both_servers_at_once(pair, sql):
    one, two = pair()
    assert one.process.pid != two.process.pid and one.active() == two.active() == 1
    ids = add_cases(sql, 40)
    gate, out = threading.Barrier(6), []

    def go(server):
        gate.wait()
        r = server.apply(2, files("V2"))
        out.append((r.status_code, r.json().get("result") or r.json()["detail"]["code"]))

    ts = [threading.Thread(target=go, args=(s,)) for s in (one, two) * 3]
    [t.start() for t in ts]
    [t.join(100) for t in ts]
    assert len(out) == 6 and out.count((200, "applied")) == 1 and {o for o in out} <= {(200, "applied"), (200, "duplicate"), (422, "rejected")}, out
    assert sql("SELECT count(*) FROM policyversion WHERE version=2") == [(1,)] and sql("SELECT count(*) FROM policychange") == [(40,)]
    assert sql("SELECT count(*), count(DISTINCT grievance_id) FROM workorder") == [(40, 40)]
    assert sql("SELECT DISTINCT department_id, due_at, policy_version FROM grievance WHERE id LIKE 'NS-8%'") == [("D021", "2026-01-05 09:30:00.000000", 2)]
    assert one.active() == two.active() == 2 and one.http.get("/api/audit-logs/verify").json()["ok"] and len(ids) == 40


def test_the_same_rejection_sent_to_both_servers_at_once(pair, sql):
    one, two = pair()
    ids = add_cases(sql, 8)
    sql("UPDATE grievance SET status = 'PROVISIONALLY_CLOSED', citizen_hmac = :h", h=hmac_identity(PHONE, "t"))
    for gid in ids:
        gate, out = threading.Barrier(4), []

        def go(server):
            gate.wait()
            out.append(server.http.post(f"/api/grievances/{gid}/dispute", json={"phone": PHONE, "reason": "not fixed"}).status_code)

        ts = [threading.Thread(target=go, args=(s,)) for s in (one, two) * 2]
        [t.start() for t in ts]
        [t.join(60) for t in ts]
        assert sorted(out) == [200, 409, 409, 409], (gid, out)
    assert sql("SELECT grievance_id, count(*) FROM reworkdeadline GROUP BY 1 ORDER BY 1") == [(i, 1) for i in ids]
    assert sql("SELECT DISTINCT priority, due_at FROM grievance") == [("HIGH", "2026-01-06 09:30:00.000000")]
    assert sql("SELECT count(*) FROM statusevent WHERE to_status = 'REOPENED' AND from_status != to_status") == [(8,)]
    assert one.http.get("/api/audit-logs/verify").json()["ok"] is True


def test_both_servers_escalating_at_once_escalate_every_deadline_once(pair, sql):
    """Overdue in both ways: the original deadline of ten cases, and the rework deadline of ten that were reopened."""
    one, two = pair()
    old, again = add_cases(sql, 10), add_cases(sql, 10, "NS-9")
    sql("INSERT INTO reworkdeadline (grievance_id, round, opened_at, due_at, sla_days, opened_by) VALUES (:g, 2, '2026-02-01 09:30:00.000000', '2026-02-04 09:30:00.000000', 3, 'x')",
        many=[{"g": g} for g in again])
    sql("UPDATE grievance SET rework_due_at = '2026-02-04 09:30:00.000000', status = 'REOPENED' WHERE id LIKE 'NS-9%'")
    sql("INSERT INTO checkpointfired (grievance_id, checkpoint, fired_at) VALUES (:g, :c, '2026-01-06 00:00:00.000000')", many=[{"g": g, "c": c} for g in again for c in ("escalate", "rework1:escalate")])
    codes = []
    for _ in range(4):
        gate = threading.Barrier(4)

        def go(server):
            gate.wait()
            codes.append(server.http.post("/api/admin/watchdog/tick", json={}).status_code)

        ts = [threading.Thread(target=go, args=(s,)) for s in (one, two) * 2]
        [t.start() for t in ts]
        [t.join(60) for t in ts]
    count = dict(sql("SELECT grievance_id, count(*) FROM alert WHERE kind = 'escalation' GROUP BY 1"))
    assert count == {g: 1 for g in old + again}, (codes, count)
    told = dict(sql("SELECT grievance_id, count(*) FROM outboxmessage WHERE template = 'escalation' AND channel != 'webhook' GROUP BY 1"))
    assert told == count, told
    assert set(codes) == {200}, codes
    assert sql("SELECT count(*) FROM checkpointfired WHERE checkpoint = 'rework2:escalate'") == [(10,)]
    assert one.http.get("/api/audit-logs/verify").json()["ok"] is True


def test_officers_working_on_both_servers_during_updates(pair, sql):
    """Writes go on in both processes while three versions follow each other: no error, no broken chain, no case left behind."""
    one, two = pair()
    ids, stop, bad, done = add_cases(sql, 60), threading.Event(), [], []

    def work(server, mine):
        while not stop.is_set():
            for gid in mine:
                if stop.is_set():
                    return
                r = server.http.post(f"/api/grievances/{gid}/remind", json={"phone": "9876500001"}) if len(done) % 3 == 0 else \
                    server.http.patch(f"/api/grievances/{gid}/status", json={"status": "IN_PROGRESS" if len(done) % 2 else "ASSIGNED"})
                done.append(r.status_code)
                if r.status_code >= 500:
                    bad.append((gid, r.text[:200], server.said()[-900:]))

    ts = [threading.Thread(target=work, args=(s, ids[i::4])) for i, s in enumerate((one, two, one, two))]
    [t.start() for t in ts]
    time.sleep(0.5)
    results = [(s.apply(v, files(f"V{v}")).status_code) for v, s in ((2, one), (3, two), (4, one))]
    time.sleep(0.5)
    stop.set()
    [t.join(60) for t in ts]
    assert results == [200, 200, 200] and not bad, (results, bad[:1])
    assert len(done) > 30
    assert sql("SELECT DISTINCT department_id, due_at, policy_version FROM grievance WHERE id LIKE 'NS-8%'") == [("D021", "2026-01-04 09:30:00.000000", 4)]
    assert two.http.get("/api/audit-logs/verify").json()["ok"]


def test_a_server_killed_in_the_middle_of_an_update_leaves_no_trace(pair, sql, tmp_path):
    one, two = pair()
    add_cases(sql, 2500)
    tables = ("activepolicy", "policyversion", "policychange", "workorder", "statusevent", "ledgerentry", "outboxmessage", "policyattempt")
    count = lambda: [sql(f"SELECT count(*) FROM {t}")[0][0] for t in tables] + sql("SELECT department_id, count(*) FROM grievance GROUP BY 1")  # noqa: E731
    before = count()
    t = threading.Thread(target=lambda: pytest.raises(httpx.HTTPError, one.apply, 2, files("V2")))
    t.start()
    wal = tmp_path / "shared.db-wal"
    size = wal.stat().st_size if wal.exists() else 0
    time.sleep(1.2)  # well inside: this many cases take several seconds
    assert t.is_alive() and one.process.poll() is None
    began = time.monotonic()
    assert two.http.get("/health").status_code == 200 and two.active() == 1 and time.monotonic() - began < 2  # readers are not held up
    one.process.kill()
    t.join(20)
    assert count() == before, size
    assert sql("PRAGMA integrity_check") == [("ok",)] and two.active() == 1
    r = two.apply(2, files("V2"))
    assert r.status_code == 200 and r.json()["cases_changed"] == 2500 and two.http.get("/api/audit-logs/verify").json()["ok"]


@needs_redis
def test_a_real_redis_between_two_servers(pair, sql):
    redis = real_redis.RealRedis(free_port())
    try:
        assert redis.client.info("server")["redis_version"]
        one, two = pair(redis.url)
        add_cases(sql, 5)
        key = "nyaya:policy:district:v{}".format
        assert until(lambda: redis.client.pubsub_numsub("nyaya:policy:changed")[0][1] == 2)

        # the event alone makes the other server load the new version: nothing is asked of it meanwhile
        assert one.apply(2, files("V2")).json()["cache_told"] is True
        assert until(lambda: "policy V2 of district is in use" in two.said()), two.said()
        assert redis.client.exists(key(2)) and 0 < redis.client.ttl(key(2)) <= 86400
        assert two.active() == 2 and two.rule() == ("Road Inspection Cell", 4)

        # a missed event: its subscription is cut just before the next version
        assert redis.client.client_kill_filter(_type="pubsub") >= 2
        assert one.apply(3, files("V3")).status_code == 200
        assert "policy V3 of district is in use" not in two.said()
        assert two.active() == 3 and two.rule()[1] == 2  # at its very next request
        assert not redis.client.exists(key(2))

        # an old or forged entry under the new version's name
        old = json.loads(redis.client.get(key(3)))
        assert until(lambda: redis.client.pubsub_numsub("nyaya:policy:changed")[0][1] == 2)  # it subscribed again by itself
        redis.client.client_kill_filter(_type="pubsub")
        assert one.apply(4, files("V4")).status_code == 200
        redis.client.set(key(4), json.dumps({**old, "version": 4}))
        assert two.active() == 4 and two.rule()[1] == 3

        # Redis hangs: slower, still right
        assert until(lambda: redis.client.pubsub_numsub("nyaya:policy:changed")[0][1] == 2)
        redis.client.execute_command("CLIENT", "PAUSE", 15000, "ALL")
        began = time.monotonic()
        r = one.apply(5, variant(9))
        took = time.monotonic() - began
        assert r.status_code == 200 and r.json()["cache_told"] is False and took < 12, took
        began = time.monotonic()
        assert two.active() == 5 and two.rule()[1] == 9 and time.monotonic() - began < 12

        # Redis dies: updates and requests go on
        redis.stop()
        assert one.apply(6, variant(8)).json()["cache_told"] is False
        assert two.active() == 6 and two.rule()[1] == 8

        # it comes back empty: both servers use it again by themselves
        redis.start()
        assert until(lambda: redis.client.pubsub_numsub("nyaya:policy:changed")[0][1] == 2, 15)
        assert two.apply(7, variant(7)).json()["cache_told"] is True
        assert until(lambda: "policy V7 of district is in use" in one.said())
        assert one.rule()[1] == two.rule()[1] == 7
        assert sql("SELECT DISTINCT policy_version FROM grievance WHERE id LIKE 'NS-8%'") == [(7,)] and one.http.get("/api/audit-logs/verify").json()["ok"]
    finally:
        redis.stop()


@needs_redis
def test_no_request_begun_after_an_update_ever_sees_old_rules(pair, sql):
    """The other server is asked without a pause while versions change, its subscription being cut again and again."""
    redis = real_redis.RealRedis(free_port())
    try:
        one, two = pair(redis.url)
        applied, stale, asked, stop = [1], [], [], threading.Event()

        def ask():
            with httpx.Client(base_url=two.http.base_url, headers=auth(), timeout=30) as h:
                while not stop.is_set():
                    least = applied[-1]
                    seen = h.get("/api/admin/policy").json()["active"]
                    asked.append(seen)
                    if seen < least:
                        stale.append((least, seen))

        def cut():
            while not stop.is_set():
                redis.client.client_kill_filter(_type="pubsub")
                time.sleep(0.2)

        ts = [threading.Thread(target=ask) for _ in range(4)] + [threading.Thread(target=cut)]
        [t.start() for t in ts]
        for v in range(2, 13):
            assert one.apply(v, files(f"V{v}") if v < 5 else variant(v)).status_code == 200
            applied.append(v)
            time.sleep(0.1)  # requests between this update and the next, however fast updates are
        time.sleep(0.5)
        stop.set()
        [t.join(30) for t in ts]
        assert stale == [] and len(asked) > 50 and set(asked) >= {12} and "Traceback" not in two.said(), (stale[:3], len(asked))
    finally:
        redis.stop()
