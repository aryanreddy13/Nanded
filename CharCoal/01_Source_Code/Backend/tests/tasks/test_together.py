"""Several officers at the same moment: threads on one server, and two servers on one database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlmodel import Session

from app.db.models import LedgerEntry
from app.ledger import chain
from tests.auth import auth
from tests.rules.test_two_servers import Server
from tests.tasks.helpers import GID, LIGHT, ROAD, TaskTransfer, WATER, act, burst, items, mails, ok, plan, rid, rows, status_of, task


def together(*calls):
    gate = Barrier(len(calls))

    def go(f):
        gate.wait()
        return f()
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result() for f in [pool.submit(go, f) for f in calls]]


def sound(app):
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok


def test_of_several_transfers_at_once_only_one_counts(live):
    c, app = live
    burst(app)
    ok(plan(c))
    v = task(c, LIGHT)["version"]
    out = together(*[lambda d=d: act(c, LIGHT, "transfer", version=v, to_department_id=d, reason="not for this office") for d in ("D008", "D003", "D001", "D004")])
    assert sorted(r.status_code for r in out) == [200, 409, 409, 409]
    assert len(rows(app, TaskTransfer)) == 1 and len(mails(app, "task_transferred")) == 1
    sound(app)


def test_the_same_request_sent_many_times_at_once_counts_once(live):
    c, app = live
    burst(app)
    ok(plan(c))
    v, key = task(c, LIGHT)["version"], rid()
    out = together(*[lambda: act(c, LIGHT, "transfer", request_id=key, version=v, to_department_id="D008", reason="not for this office")] * 5)
    assert [r.status_code for r in out] == [200] * 5 and sum(not r.json()["repeated"] for r in out) == 1
    assert len(rows(app, TaskTransfer)) == 1


def test_two_prerequisites_finished_at_once_start_the_next_task_once(live):
    c, app = live
    burst(app)
    ok(plan(c, tasks=items(("water", "light"))))
    for t in (WATER, LIGHT):
        ok(act(c, t, "status", task(c, t)["officer_id"], status="IN_PROGRESS"))
    vs = {t: (task(c, t)["version"], task(c, t)["officer_id"]) for t in (WATER, LIGHT)}
    out = together(*[lambda t=t: act(c, t, "status", vs[t][1], version=vs[t][0], status="COMPLETED", note="Work finished and checked on the spot") for t in vs])
    assert [r.status_code for r in out] == [200, 200]
    assert status_of(c, ROAD) == ["READY"]
    assert len([m for m in mails(app, "task_ready") if ROAD in m.body_redacted]) == 1
    sound(app)


def test_two_plans_at_once_do_not_make_two_primary_tasks(live):
    c, app = live
    burst(app)
    out = together(*[lambda: plan(c)] * 3)
    assert sorted(r.status_code for r in out) == [201, 409, 409]
    assert len([e for e in rows(app, LedgerEntry) if "TASKS_CREATED" in e.record_json]) == 1


def test_two_servers_agree_on_one_transfer_and_one_activation(tmp_path):
    import types

    from sqlmodel import create_engine

    from app.domain.loader import load_domain
    from tests.rules.helpers import ROOT
    a = Server(tmp_path, "a").ready()
    b = Server(tmp_path, "b").ready()
    try:
        app = types.SimpleNamespace(state=types.SimpleNamespace(engine=create_engine(f"sqlite:///{(tmp_path / 'shared.db').as_posix()}"), domain=load_domain("district", ROOT)))
        burst(app)
        ok(plan(a.http))
        v = task(b.http, LIGHT)["version"]
        out = together(*[lambda s=s, d=d: act(s.http, LIGHT, "transfer", version=v, to_department_id=d, reason="not for this office") for s in (a, b) for d in ("D008", "D003")])
        assert sorted(r.status_code for r in out) == [200, 409, 409, 409], [r.text for r in out]
        who = task(a.http, WATER)["officer_id"]
        ok(act(a.http, WATER, "status", who, status="IN_PROGRESS"))
        v = task(a.http, WATER)["version"]
        done = together(*[lambda s=s: act(s.http, WATER, "status", who, version=v, status="COMPLETED", note="Work finished and checked on the spot") for s in (a, b)])
        assert sorted(r.status_code for r in done) == [200, 409]
        assert status_of(b.http, ROAD) == ["READY"]
        assert len([m for m in mails(app, "task_ready") if ROAD in m.body_redacted]) == 1
        assert a.http.get(f"/api/grievances/{GID}", headers=auth()).status_code == 200
        sound(app)
        app.state.engine.dispose()
    finally:
        for s in (a, b):
            s.process.terminate()
            s.process.wait(20)
            s.out.close()


def test_a_reassigned_case_does_not_undo_work_finished_at_that_moment(live, monkeypatch):
    """The reassignment has looked at the task; before it writes, the department completes it."""
    from app.core import tasks as core
    from app.db.models import Grievance

    c, app = live
    burst(app)
    ok(plan(c))
    ok(act(c, WATER, "status", "D002", status="IN_PROGRESS"))
    real, done = core.update, []

    def meanwhile(*a):
        if not done:
            done.append(1)
            ok(act(c, WATER, "status", "D002", status="COMPLETED", note="Pipe replaced and pressure tested"))
        return real(*a)

    monkeypatch.setattr(core, "update", meanwhile)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, GID)
        g.officer_id = g.department_id = "D009"
        core.case_moved(s, g, "SUPERVISOR")
        s.commit()
    assert done
    t = task(c, WATER)
    assert (t["status"], t["officer_id"]) == ("COMPLETED", "D002")
    assert task(c, ROAD)["status"] == "READY"
    sound(app)
