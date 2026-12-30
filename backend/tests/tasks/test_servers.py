"""Two server processes, one database and a genuine Redis: the same task touched on both at the same moment. Every
situation is repeated on several cases, because one try may miss the moment."""
import json
import types

import pytest
from sqlmodel import Session, create_engine

from app.core.closure_flow import provisionally_close
from app.db.models import Alert, DepartmentTask, Grievance, LedgerEntry, OutboxMessage, TaskEvent, TaskTransfer
from app.domain.loader import load_domain
from tests.auth import auth
from tests.rules import real_redis
from tests.rules.helpers import PHONE, ROOT, case, files
from tests.rules.test_two_servers import Server, free_port, needs_redis, until
from tests.tasks.helpers import SENIOR, act, burst, items, ok, plan, rid, rows, status_of, task
from tests.tasks.test_together import sound, together

pytestmark = needs_redis
ROUNDS = 5
DONE = "Work finished and checked on the spot"


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    folder, redis, made = tmp_path_factory.mktemp("servers"), real_redis.RealRedis(free_port()), []
    try:
        for name in ("a", "b"):  # one after the other: the first one fills the empty database
            made.append(Server(folder, name, redis.url).ready())
        assert redis.client.info("server")["redis_version"]
        assert until(lambda: redis.client.pubsub_numsub("nyaya:policy:changed")[0][1] == 2)
        engine = create_engine(f"sqlite:///{(folder / 'shared.db').as_posix()}", connect_args={"timeout": 30})
        yield made[0], made[1], types.SimpleNamespace(state=types.SimpleNamespace(engine=engine, domain=load_domain("district", ROOT)))
        engine.dispose()
        for s in made:
            assert "Traceback" not in s.said(), s.said()[-3000:]
    finally:
        for s in made:
            s.stop()
        redis.stop()


def cases(app, a, start: int, tasks=None, n=ROUNDS):
    for i in range(n):
        gid = f"NND-2026-{start + i:06d}"
        burst(app, gid)
        ok(plan(a.http, gid, tasks))
        yield gid


def codes(out):
    assert all(r.status_code < 500 for r in out), [r.text for r in out]
    return sorted(r.status_code for r in out)


def mail(app, gid, template):
    return rows(app, OutboxMessage, grievance_id=gid, template=template)


def begin(s, tid):
    who = task(s.http, tid)["officer_id"]
    ok(act(s.http, tid, "status", who, status="IN_PROGRESS"))
    return who, task(s.http, tid)["version"]


def test_two_officers_transfer_the_same_task(both):
    a, b, app = both
    for gid in cases(app, a, 1000):
        t, v = f"{gid}-T2", task(b.http, f"{gid}-T2")["version"]
        out = together(*[lambda s=s, d=d, o=o: act(s.http, t, "transfer", o, version=v, to_department_id=d, reason="not for this office")
                         for s, d, o in ((a, "D008", "SUPERVISOR"), (b, "D003", "SUPERVISOR"))])
        assert codes(out) == [200, 409]
        (moved,) = rows(app, TaskTransfer, task_id=t)
        now = task(b.http, t)
        assert now["department_id"] == moved.to_department_id and now["officer_id"] == moved.to_officer_id and now["version"] == v + 1
        assert [m.recipient_ref for m in mail(app, gid, "task_transferred")] == [f"officer:{moved.to_officer_id}"]
    sound(app)


def test_two_officers_complete_the_same_task(both):
    a, b, app = both
    for gid in cases(app, a, 1100):
        t = f"{gid}-T1"
        who, v = begin(a, t)
        out = together(lambda: act(a.http, t, "status", who, version=v, status="COMPLETED", note=DONE), lambda: act(b.http, t, "status", "SUPERVISOR", version=v, status="COMPLETED", note=DONE))
        assert codes(out) == [200, 409]
        assert len([e for e in rows(app, TaskEvent, task_id=t) if e.to_status == "COMPLETED"]) == 1
        assert status_of(b.http, f"{gid}-T3") == ["READY"] and len(mail(app, gid, "task_ready")) == 1


def test_a_prerequisite_is_completed_while_the_other_server_looks_at_what_waits(both):
    a, b, app = both
    for gid in cases(app, a, 1200):
        first, last = f"{gid}-T1", f"{gid}-T3"
        who, v = begin(a, first)
        road, w = task(b.http, last)["officer_id"], task(b.http, last)["version"]
        out = together(lambda: act(a.http, first, "status", who, version=v, status="COMPLETED", note=DONE),
                       *[lambda n=n: act(b.http, last, "status", road, version=w + n, status="IN_PROGRESS") for n in (0, 1)],
                       lambda: b.http.get(f"/api/grievances/{gid}/tasks"))
        codes(out)
        assert out[0].status_code == 200 and out[1].status_code == 409  # as it was seen, it still had to wait
        seen = {t["id"]: t for t in out[3].json()["tasks"]}
        assert (seen[first]["status"] == "COMPLETED") == (seen[last]["status"] != "BLOCKED")  # never half of it
        assert status_of(b.http, last) == ["IN_PROGRESS" if out[2].status_code == 200 else "READY"]
        assert len([e for e in rows(app, TaskEvent, task_id=last) if e.to_status == "READY"]) == 1 and len(mail(app, gid, "task_ready")) == 1


def test_two_prerequisites_are_completed_on_two_servers(both):
    a, b, app = both
    for gid in cases(app, a, 1300, items(("water", "light"))):
        one, two = f"{gid}-T1", f"{gid}-T2"
        (x, v), (y, w) = begin(a, one), begin(b, two)
        out = together(lambda: act(a.http, one, "status", x, version=v, status="COMPLETED", note=DONE), lambda: act(b.http, two, "status", y, version=w, status="COMPLETED", note=DONE))
        assert codes(out) == [200, 200]
        assert status_of(a.http, f"{gid}-T3") == ["READY"] and len([e for e in rows(app, TaskEvent, task_id=f"{gid}-T3") if e.to_status == "READY"]) == 1
        assert len(mail(app, gid, "task_ready")) == 1


@pytest.mark.parametrize("same", [False, True], ids=["two officers", "one request sent to both"])
def test_a_loop_found_on_both_servers_reaches_the_senior_officer_once(both, same):
    a, b, app = both
    for gid in cases(app, a, 1400 + 100 * same):
        t = f"{gid}-T2"
        ok(act(a.http, t, "transfer", to_department_id="D008", reason="not for this office"))
        v, key = task(b.http, t)["version"], rid()
        out = together(*[lambda s=s, o=o: act(s.http, t, "transfer", o, key if same else rid(), v, to_department_id="D005", reason="this is not ours either")
                         for s, o in ((a, "SUPERVISOR"), (b, "SUPERVISOR" if same else "SUPERVISOR"))])
        assert codes(out) == ([200, 200] if same else [200, 409])
        if same:
            assert sorted(r.json()["repeated"] for r in out) == [False, True] and {r.json()["outcome"] for r in out} == {"escalated"}
        now = task(a.http, t)
        assert (now["status"], now["department_id"], now["escalated_to"]) == ("ESCALATED", "D008", SENIOR)
        assert [m.recipient_ref for m in mail(app, gid, "task_loop")] == [f"officer:{SENIOR}"]
        assert len([x for x in rows(app, Alert, grievance_id=gid) if x.kind == "task_loop"]) == 1
        found = [r for r in (json.loads(e.record_json) for e in rows(app, LedgerEntry)) if r["record_id"] == gid and r["decision"] == "HANDOFF_LOOP_ESCALATED"]
        assert len(found) == 1 and [x.outcome for x in rows(app, TaskTransfer, task_id=t)] == ["moved", "stopped"]
        sent = lambda: [r for r in (json.loads(e.record_json) for e in rows(app, LedgerEntry)) if r["record_id"] == gid and r["decision"] == "DELIVERED"]  # noqa: E731
        assert until(lambda: all(m.delivered for m in rows(app, OutboxMessage, grievance_id=gid)), 20)
        assert len(sent()) == len(rows(app, OutboxMessage, grievance_id=gid))  # both servers send, each message once
        end = together(*[lambda s=s, d=d: act(s.http, t, "resolve", SENIOR, version=now["version"], department_id=d, note="Final decision") for s, d in ((a, "D005"), (b, "D008"))])
        assert codes(end) == [200, 409]
        assert [x.outcome for x in rows(app, TaskTransfer, task_id=t)] == ["moved", "stopped", "decided"] and status_of(b.http, t) == ["READY"]
    sound(app)


def test_the_case_closes_on_one_server_while_rework_is_planned_on_the_other(both):
    a, b, app = both
    for i in range(ROUNDS):
        gid = f"NND-2026-{1600 + i:06d}"
        burst(app, gid)
        ok(plan(a.http, gid, items()[:1]))
        who, v = begin(a, f"{gid}-T1")
        ok(act(a.http, f"{gid}-T1", "status", who, version=v, status="COMPLETED", note=DONE))

        def close():
            from app.core.tasks import TaskError
            with Session(app.state.engine) as s:
                try:
                    provisionally_close(s, s.get(Grievance, gid), app.state.domain, "HUMAN", "SUPERVISOR", "verified")
                    s.commit()
                    return 200
                except TaskError as e:
                    s.rollback()
                    return e.status
        out = together(close, lambda: b.http.post(f"/api/grievances/{gid}/tasks", json={"request_id": rid(), "seen": 1, "tasks": items()[1:2]}))
        assert sorted((out[0], out[1].status_code)) in ([200, 409], [201, 409]), (out[0], out[1].text)
        closed, left = case(app, gid).status == "PROVISIONALLY_CLOSED", [t for t in rows(app, DepartmentTask, grievance_id=gid) if t.status != "COMPLETED"]
        assert closed != bool(left)


def test_both_watchdogs_announce_an_overdue_task_once(both):
    a, b, app = both
    from sqlalchemy import text
    gid = next(cases(app, a, 1700, n=1))
    with app.state.engine.begin() as conn:
        conn.execute(text("UPDATE departmenttask SET due_at='2026-01-02 00:00:00.000000' WHERE id=:i"), {"i": f"{gid}-T2"})
    assert codes(together(*[lambda s=s: s.http.post("/api/admin/watchdog/tick", json={}) for s in (a, b)])) == [200, 200]
    assert len([x for x in rows(app, Alert, grievance_id=gid) if x.kind == "task_overdue"]) == 1
    to = [m.recipient_ref for m in mail(app, gid, "task_overdue")]
    assert len(to) == len(set(to)) >= 1


def test_a_policy_update_while_departments_work(both):  # the last one: from here on V2 is in force
    a, b, app = both
    ids = list(cases(app, a, 1800, n=6))
    fresh = [f"NND-2026-{1900 + i:06d}" for i in range(4)]
    [burst(app, g) for g in fresh]
    versions = {g: [task(b.http, f"{g}-T{n}")["version"] for n in (1, 2)] for g in ids}
    calls = [lambda: a.apply(2, files("V2"))]
    for g in ids[:3]:
        calls.append(lambda g=g: act(b.http, f"{g}-T2", "transfer", version=versions[g][1], to_department_id="D008", reason="not for this office"))
    for g in ids[3:]:
        calls.append(lambda g=g: act(b.http, f"{g}-T1", "status", "D002", version=versions[g][0], status="IN_PROGRESS"))
    calls += [lambda g=g: plan(b.http, g) for g in fresh]
    out = together(*calls)
    codes(out)
    assert out[0].status_code == 200 and a.active() == b.active() == 2
    assert all(r.status_code == 200 for r in out[1:4]) and all(r.status_code in (201,) for r in out[7:]), [r.text for r in out if r.status_code >= 400]
    for r in out[4:7]:
        assert r.status_code in (200, 403, 409)  # started, or meanwhile somebody else's
    new = {r[0]: r[1] for r in (("C003", "D022"), ("C001", "D021"))}
    for g in ids + fresh:
        c = case(app, g)
        water = next(t for t in rows(app, DepartmentTask, grievance_id=g) if t.number == 1)
        assert c.policy_version == 2 and c.department_id == new["C003"], g
        assert (water.department_id, water.officer_id) == (c.department_id, c.officer_id), g  # it went along with the case
        assert c.status in ("ASSIGNED", "IN_PROGRESS") and str(c.submitted_at).startswith("2026-01-01")
    for g in fresh:  # planned before the update with the old rules, or after it with the new ones, never with a mixture
        road = next(t for t in rows(app, DepartmentTask, grievance_id=g) if t.number == 3)
        assert road.department_id in ("D001", new["C001"])
    assert [x.outcome for g in ids[:3] for x in rows(app, TaskTransfer, task_id=f"{g}-T2")] == ["moved"] * 3
    sound(app)
    assert PHONE and auth(SENIOR)
