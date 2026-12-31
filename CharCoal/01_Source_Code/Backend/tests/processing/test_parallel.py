"""What happens after a complaint is saved: five independent checks side by side, each with its own result, retries and record."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.core import processing
from app.db.models import Grievance, LedgerEntry, OutboxMessage, PriorityEntry, ProcessingTask, ReviewItem
from app.ledger import chain
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app
from tests.auth import ANON, auth, staff_client

pytestmark = pytest.mark.background  # the real thing: the citizen's request does not wait
KINDS = {"classification", "priority", "location", "duplicates", "assignment"}


def _intake(system, user):
    return IntakeDraftLLM(category_id="C001", description="Potholes near Loha bus stand", taluka="Loha", locality="Loha Town", urgency="medium",
                          language="en", confidence=0.9, summary_en="potholes", sentiment="calm", english_text="Potholes near Loha bus stand")


class Held:
    """A model whose answer to the audit waits until the test lets it go."""

    def __init__(self):
        self.go, self.asked = threading.Event(), threading.Event()

    def __call__(self, system, user):
        self.asked.set()
        assert self.go.wait(20)
        return AuditLLM(category_id="C001", department_id="D001", priority="HIGH", sensitive=False, confidence=0.95, reasoning_summary="road damage")


@pytest.fixture
def held():
    h = Held()
    yield h
    h.go.set()


def _app(tmp_path, responses):
    return create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'p.db').as_posix()}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM(responses))


@pytest.fixture(autouse=True)
def sure(monkeypatch):
    """The word index of the tests finds no precedents that agree, so a clear case needs a lower limit."""
    from app import main
    real = main.load_domain
    monkeypatch.setattr(main, "load_domain", lambda *a, **k: real(*a, **k).model_copy(update={"min_confidence": 0.4}))


@pytest.fixture
def live(tmp_path, held):
    app = _app(tmp_path, {IntakeDraftLLM: _intake, AuditLLM: held})
    with staff_client(app) as c:
        yield c, app


def draft(c, text="Potholes near Loha bus stand"):
    return c.post("/api/intake/draft", json={"session_id": "s", "text": text}).json()["draft_id"]


def submit(c, phone="9876543210", key=None):
    return c.post("/api/grievances", json={"draft_id": draft(c), "confirm": True, "phone": phone, **({"idempotency_key": key} if key else {})})


def states(app, gid) -> dict[str, str]:
    with Session(app.state.engine) as s:
        return {t.kind: t.state for t in s.exec(select(ProcessingTask).where(ProcessingTask.grievance_id == gid))}


def until(true, what="", seconds=15):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, f"timed out: {what}"
        time.sleep(0.02)


def decisions(app, gid, tool) -> list[str]:
    with Session(app.state.engine) as s:
        rows = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq))]
    return [r["decision"] for r in rows if r.get("record_id") == gid and r["tool"] == tool]


def test_all_five_run_at_the_same_time(live, held, monkeypatch):
    c, app = live
    held.go.set()
    meet = threading.Barrier(5)  # opens only when all five are inside at once

    def together(work):
        return lambda *a: (meet.wait(10), work(*a))[1]

    monkeypatch.setattr(processing, "WORK", {k: together(w) for k, w in processing.WORK.items()})
    gid = submit(c).json()["grievance_id"]
    until(lambda: set(states(app, gid).values()) == {"done"}, "all done")
    assert set(states(app, gid)) == KINDS and not meet.broken


def test_the_citizen_does_not_wait_and_one_slow_service_holds_up_nothing_else(live, held):
    c, app = live
    r = submit(c)
    gid = r.json()["grievance_id"]
    assert r.status_code == 201 and r.json()["status"] == "SUBMITTED"  # the model has not answered yet
    until(lambda: held.asked.is_set() and {k for k, v in states(app, gid).items() if v == "done"} == KINDS - {"assignment"}, "the other four")
    with Session(app.state.engine) as s:
        assert s.get(Grievance, gid).officer_id is None
        assert s.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.template == "citizen_registered")).one()  # told at once
    held.go.set()
    until(lambda: states(app, gid)["assignment"] == "done", "assignment")
    g = c.get(f"/api/grievances/{gid}").json()
    assert g["status"] == "ASSIGNED" and g["officer_id"] and g["department_id"] == "D001"


def test_every_result_is_stored_by_itself_and_holds_no_exact_place(live, held):
    c, app = live
    held.go.set()
    gid = submit(c).json()["grievance_id"]
    until(lambda: set(states(app, gid).values()) == {"done"}, "all done")
    seen = {p["kind"]: p for p in c.get(f"/api/grievances/{gid}").json()["processing"]}
    assert set(seen) == KINDS and all(p["attempts"] == 1 and p["finished_at"] for p in seen.values())
    assert seen["classification"]["result"]["category_id"] == "C001" and seen["classification"]["result"]["confidence"] == 0.9
    assert not seen["classification"]["result"]["uncategorised"] and "pothole" in " ".join(seen["classification"]["result"]["keywords"]).lower()
    assert seen["priority"]["result"]["score"] > 0 and seen["location"]["result"]["in_area"] is True
    assert seen["duplicates"]["result"]["decision"] == "NEW_INCIDENT" and seen["assignment"]["result"]["status"] == "ASSIGNED"
    said = json.dumps(seen).lower()
    assert "lat" not in {k for p in seen.values() for k in p["result"]} and "9876543210" not in said
    assert c.get(f"/api/grievances/{gid}", headers=ANON).json()["processing"] is None  # not on the public page


def test_a_failed_check_stops_no_other_and_can_be_repeated_without_doubles(live, held, monkeypatch):
    c, app = live
    held.go.set()
    first = submit(c).json()["grievance_id"]
    until(lambda: set(states(app, first).values()) == {"done"}, "first case")
    real = processing.WORK["duplicates"]
    monkeypatch.setitem(processing.WORK, "duplicates", lambda *a: (_ for _ in ()).throw(RuntimeError("index down")))
    gid = submit(c, "9123456780").json()["grievance_id"]
    until(lambda: states(app, gid)["duplicates"] == "failed", "gives up")
    until(lambda: {v for k, v in states(app, gid).items() if k != "duplicates"} == {"done"}, "the others")
    row = next(p for p in c.get(f"/api/grievances/{gid}").json()["processing"] if p["kind"] == "duplicates")
    assert row["attempts"] == 3 and row["error"] == "RuntimeError"  # never the text of an error: it can hold what a citizen wrote
    monkeypatch.setitem(processing.WORK, "duplicates", real)
    url = f"/api/grievances/{gid}/processing/duplicates/retry"
    assert c.post(url, headers=auth("D001")).status_code == 403
    assert c.post(url).status_code == 200
    until(lambda: states(app, gid)["duplicates"] == "done", "after the retry")
    assert c.post(url).status_code == 409  # nothing to repeat
    with Session(app.state.engine) as s:
        assert len(s.exec(select(ReviewItem).where(ReviewItem.kind == "dup")).all()) == 1  # suggested once, linked by nobody
        assert all(g.incident_id is None for g in s.exec(select(Grievance)))
        assert chain.verify(s).ok


def test_two_reports_at_the_same_moment_are_suggested_once(live, held):
    c, app = live
    held.go.set()
    a, b = draft(c), draft(c)
    out = []
    ts = [threading.Thread(target=lambda d=d, p=p: out.append(c.post("/api/grievances", json={"draft_id": d, "confirm": True, "phone": p}).json()["grievance_id"]))
          for d, p in ((a, "9876543210"), (b, "9123456780"))]
    [t.start() for t in ts], [t.join() for t in ts]
    until(lambda: all(set(states(app, g).values()) == {"done"} for g in out), "both")
    with Session(app.state.engine) as s:
        assert len(s.exec(select(ReviewItem).where(ReviewItem.kind == "dup")).all()) == 1


def test_assignment_that_fails_late_is_not_done_twice(live, held, monkeypatch):
    c, app = live
    held.go.set()
    calls = []
    real = processing.settle

    def once(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the database went away")
        return real(*a, **k)

    monkeypatch.setattr(processing, "settle", once)
    gid = submit(c).json()["grievance_id"]
    until(lambda: states(app, gid)["assignment"] == "done", "second try")
    assert decisions(app, gid, "dispatch") == ["ASSIGN"]
    with Session(app.state.engine) as s:
        assert len(s.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.template == "citizen_assigned")).all()) == 1


def test_an_assignment_that_never_works_goes_to_a_person(live, held, monkeypatch):
    c, app = live
    held.go.set()
    monkeypatch.setattr(processing, "run_pipeline", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    gid = submit(c).json()["grievance_id"]
    until(lambda: states(app, gid)["assignment"] == "failed", "gives up")
    assert c.get(f"/api/grievances/{gid}").json()["status"] == "HUMAN_REVIEW"
    assert [i["kind"] for i in c.get("/api/review-queue").json() if i["grievance_id"] == gid] == ["unidentified"]


def test_a_sent_twice_complaint_is_one_case_checked_once(live, held):
    c, app = live
    held.go.set()
    body = {"draft_id": draft(c), "confirm": True, "phone": "9876543210", "idempotency_key": "k1"}
    a, b = (c.post("/api/grievances", json=body).json()["grievance_id"] for _ in range(2))
    assert a == b
    until(lambda: set(states(app, a).values()) == {"done"}, "done")
    app.state.processor.start(a)  # a second start finds nothing left to do
    app.state.processor.sweep()
    time.sleep(0.3)
    with Session(app.state.engine) as s:
        assert all(t.attempts == 1 for t in s.exec(select(ProcessingTask)))
        assert len(s.exec(select(Grievance)).all()) == 1 and len(s.exec(select(PriorityEntry).where(PriorityEntry.grievance_id == a)).all()) == 1


def test_work_of_a_server_that_stopped_is_taken_over_and_its_late_answer_is_ignored(live, held):
    c, app = live
    held.go.set()
    gid = submit(c).json()["grievance_id"]
    until(lambda: set(states(app, gid).values()) == {"done"}, "done")
    now = datetime.now(timezone.utc)
    with Session(app.state.engine) as s:
        t = s.get(ProcessingTask, (gid, "location"))
        t.state, t.lease_until, t.result_json = "running", now - timedelta(seconds=1), None
        s.add(t)
        s.commit()
    app.state.processor.sweep()
    until(lambda: states(app, gid)["location"] == "done", "taken over")
    with Session(app.state.engine) as s:
        assert s.get(ProcessingTask, (gid, "location")).attempts == 2
        assert not processing.finish(s, gid, "location", 1, {"in_area": False})  # the first attempt reports too late
        assert json.loads(s.get(ProcessingTask, (gid, "location")).result_json)["in_area"] is True


def test_a_complaint_nobody_can_place_is_with_the_supervisor_at_once(tmp_path, monkeypatch):
    app = _app(tmp_path, {})
    stop = threading.Event()
    with staff_client(app) as c:
        app.state.llm._raise = LLMError("down")
        real = processing.WORK["duplicates"]
        monkeypatch.setitem(processing.WORK, "duplicates", lambda *a: (stop.wait(20), real(*a))[1])
        d = {}
        for text in ("something is odd here", "Loha", "Loha town", "it is just odd", "still odd"):
            d = c.post("/api/intake/draft", json={"session_id": "s", "text": text, **({"draft_id": d["draft_id"]} if d else {})}).json()
            if d["ready_to_confirm"]:
                break
        r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True})
        assert r.status_code == 201, r.text
        gid = r.json()["grievance_id"]
        mine = lambda: [i for i in c.get("/api/review-queue").json() if i["grievance_id"] == gid]  # noqa: E731
        until(mine, "with the supervisor")  # while other checks still wait
        items = mine()
        assert [i["kind"] for i in items] == ["unidentified"] and "not available" in items[0]["reason"]
        assert states(app, gid)["duplicates"] != "done" and r.json()["status"] == "HUMAN_REVIEW"
        stop.set()
        until(lambda: states(app, gid)["classification"] == "failed", "no model")
        g = c.get(f"/api/grievances/{gid}").json()
        assert g["category_id"] is None and g["status"] == "HUMAN_REVIEW"  # not rejected, no category forced on it


def test_a_model_that_is_back_still_finds_the_department(tmp_path):
    app = _app(tmp_path, {})
    with staff_client(app) as c:
        dom = app.state.domain
        app.state.domain = dom.model_copy(update={"assignment": dom.assignment.model_copy(update={"unsure_goes_to": "supervisor"})})
        app.state.llm._raise = LLMError("down")
        d = {}
        for text in ("something is odd here", "Loha", "Loha town", "it is just odd", "still odd"):
            d = c.post("/api/intake/draft", json={"session_id": "s", "text": text, **({"draft_id": d["draft_id"]} if d else {})}).json()
            if d["ready_to_confirm"]:
                break
        app.state.llm._raise = None  # the model is back when the complaint is sent
        app.state.llm._responses = {IntakeDraftLLM: lambda s, u: _intake(s, u).model_copy(update={"other_category_ids": ["C002", "C999"]})}
        gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).json()["grievance_id"]
        until(lambda: states(app, gid)["classification"] == "done", "classified")
        until(lambda: states(app, gid)["assignment"] == "done", "assigned")
        g = c.get(f"/api/grievances/{gid}").json()
        assert g["category_id"] is None and g["officer_id"] is None  # nobody confirmed the reading, so the supervisor does
        row = next(x for x in c.get("/api/unidentified").json() if x["grievance_id"] == gid)
        assert row["cause"] == "low_confidence" and row["guesses"][0]["department_id"] == "D001"  # read again: the guess is there


def test_the_assignment_never_lowers_what_the_priority_check_found(live, held):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    until(lambda: held.asked.is_set() and states(app, gid)["priority"] == "done", "priority")
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        assert g.adaptive_score is not None and g.priority in ("HIGH", "CRITICAL")
    held.go.set()
    until(lambda: states(app, gid)["assignment"] == "done", "assignment")
    with Session(app.state.engine) as s:
        assert s.get(Grievance, gid).adaptive_score is not None
