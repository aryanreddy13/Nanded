"""Two server processes, one database and a genuine Redis: the same missed deadline seen by both at the same moment."""
import threading

import pytest
from sqlalchemy import create_engine, text

from tests.escalation.helpers import AUTHORITY
from tests.rules import real_redis
from tests.rules.test_two_servers import Server, add_cases, free_port, needs_redis

pytestmark = needs_redis


@pytest.fixture
def both(tmp_path):
    redis, made = real_redis.RealRedis(free_port()), []
    eng = create_engine(f"sqlite:///{(tmp_path / 'shared.db').as_posix()}", connect_args={"timeout": 30})

    def sql(q, many=None, **p):
        with eng.begin() as conn:
            r = conn.execute(text(q), many if many is not None else p)
            return [tuple(x) for x in r] if r.returns_rows else None

    try:
        for name in ("one", "two"):
            made.append(Server(tmp_path, name, redis.url).ready())
        yield made, sql
        for s in made:
            assert "Traceback" not in s.said(), s.said()[-3000:]
    finally:
        for s in made:
            s.stop()
        redis.stop()
        eng.dispose()


def tick_together(servers, n=2):
    gate, codes = threading.Barrier(len(servers) * n), []

    def go(s):
        gate.wait()
        codes.append(s.http.post("/api/admin/watchdog/tick", json={}).status_code)

    ts = [threading.Thread(target=go, args=(s,)) for s in list(servers) * n]
    [t.start() for t in ts]
    [t.join(90) for t in ts]
    assert codes == [200] * len(ts)


def test_one_move_one_message_and_nothing_lost_when_a_server_stops(both):
    (one, two), sql = both
    ids = add_cases(sql, 8)  # their original deadline was in January
    per_case = lambda q: dict(sql(q))  # noqa: E731
    tick_together((one, two))
    every = {i: 1 for i in ids}
    assert per_case("SELECT grievance_id, count(*) FROM escalationevent GROUP BY 1") == every
    owners = lambda: sql("SELECT DISTINCT g.officer_id, g.escalation_level, s.owner_id FROM grievance g JOIN casestanding s ON s.grievance_id = g.id")  # noqa: E731
    assert owners() == [("D001", 2, "SUPERVISOR")]  # the department keeps the work
    assert per_case("SELECT grievance_id, count(*) FROM outboxmessage WHERE template='escalation_assigned' GROUP BY 1") == every
    assert per_case("SELECT grievance_id, count(*) FROM workorder GROUP BY 1") == {}  # the department goes on with the work it has

    sql("UPDATE casestanding SET due_at = '2026-02-01 00:00:00.000000'")
    one.stop()  # what it knew is in the database
    tick_together((two,), 3)
    assert per_case("SELECT grievance_id, count(*) FROM escalationevent WHERE trigger='supervisor_sla' GROUP BY 1") == every
    assert owners() == [("D001", 2, "SUPERVISOR")]  # nobody is above the supervisor
    tick_together((two,), 3)  # and again: still once
    assert per_case(f"SELECT grievance_id, count(*) FROM outboxmessage WHERE template='human_intervention' AND recipient_ref='{AUTHORITY}' GROUP BY 1") == every
    assert sql("SELECT count(*) FROM casestanding WHERE human_at IS NOT NULL") == [(8,)] and sql("SELECT count(*) FROM escalationevent") == [(16,)]
    assert two.http.get("/api/audit-logs/verify").json()["ok"] is True
