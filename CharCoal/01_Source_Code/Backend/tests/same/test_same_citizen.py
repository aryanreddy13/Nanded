"""Part A: one citizen reports the same problem again. One case, no words lost, no higher count."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db.models import CitizenUpdate, Grievance
from app.jobs.clock import OffsetClock
from app.jobs.watchdog import run_tick
from app.llm.schemas import IntakeDraftLLM
from app.notify.channels import Notifier
from tests.auth import ANON, auth
from tests.same.helpers import FIRST, alerts, audits, case, count, draft, ledger, mails, portal, post, public, reads, row, same, send


def reading(system, user):
    """Potholes, unless the words are about something else."""
    cat = "C009" if "lamp" in user else "C002" if "bridge" in user else "C017" if "harass" in user else "C001"
    return reads(cat, text="Potholes on the main road of Loha")(system, user)


@pytest.fixture
def ctx(tmp_path):
    app = portal(tmp_path, reading, audits())
    with TestClient(app, headers=auth("SUPERVISOR")) as c:
        yield c, app


@pytest.fixture
def one(ctx):
    c, app = ctx
    return c, app, send(c).json()["grievance_id"]


def updates(app, gid):
    with Session(app.state.engine) as s:
        return list(s.exec(select(CitizenUpdate).where(CitizenUpdate.grievance_id == gid).order_by(CitizenUpdate.id)))


def later(app, hours):
    clock = OffsetClock()
    clock.advance(timedelta(hours=hours))
    app.state.clock = clock
    with Session(app.state.engine) as s:
        run_tick(s, app.state.domain, clock, Notifier.mock(s))


def test_ten_repeats_keep_one_case_a_count_of_one_and_the_priority(one):
    c, app, gid = one
    before = case(app, gid)
    for n in range(10):
        r = send(c, text=f"Potholes on the main road of Loha, still there {n}")
        assert r.status_code == 200 and r.json()["grievance_id"] == gid and r.json()["resubmission"] is True
        assert r.json()["same"]["people"] == 1 and set(r.json()["same"]["choices"]) == {"details", "urgent", "different"}
    after = case(app, gid)
    assert count(app) == 1 and (after.priority, after.adaptive_score) == (before.priority, before.adaptive_score)
    assert public(c, gid)["people"] == 1 and row(c, gid)["people"] == 1
    kept = updates(app, gid)
    assert len(kept) == 10 and "still there 9" in kept[-1].text  # nothing the citizen said is lost
    assert len(mails(app, "citizen_update")) == 10  # and the department hears of it


def test_the_words_are_redacted_and_only_who_may_read_the_case_sees_them(one):
    c, app, gid = one
    assert post(c, gid, "updates", phone=FIRST, kind="details", text="It is deeper now, call me on 9876543210").status_code == 201
    assert "9876543210" not in updates(app, gid)[0].text
    assert "deeper now" not in str(public(c, gid))
    shown = c.get(f"/api/grievances/{gid}", headers=auth("D001")).json()["citizen_updates"]
    assert "deeper now" in shown[0]["text"] and "phone" not in shown[0] and FIRST not in str(shown)
    assert post(c, gid, "updates", phone="9000000001", kind="details", text="I am somebody else").status_code == 403


def test_a_repeat_the_next_day_and_in_another_time_window_is_the_same_case(one):
    c, app, gid = one
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.submitted_at -= timedelta(days=40)  # far outside any time window of the category
        s.add(g)
        s.commit()
    assert send(c).json()["grievance_id"] == gid and count(app) == 1


def test_a_different_problem_at_the_same_place_is_a_new_case(one):
    c, app, gid = one
    r = send(c, text="The lamp on the main road of Loha is broken")
    assert r.status_code == 201 and r.json()["grievance_id"] != gid


def test_a_nearby_kind_of_the_same_subject_is_asked_about_and_never_swallowed(one):
    c, app, gid = one
    _, m = same(c, FIRST, "The bridge on the main road of Loha is broken")
    assert m["kind"] == "mine" and m["sure"] is False and m["grievance_id"] == gid
    assert send(c, text="The bridge on the main road of Loha is broken").status_code == 201


def test_this_is_a_different_problem_makes_a_new_case_out_of_the_same_words(one):
    c, app, gid = one
    d = draft(c, f"s-{FIRST}", "Another pothole on the main road of Loha")
    body = {"draft_id": d["draft_id"], "confirm": True, "phone": FIRST}
    assert c.post("/api/grievances", json=body, headers=ANON).json()["grievance_id"] == gid
    r = c.post("/api/grievances", json={**body, "different": True}, headers=ANON)
    assert r.status_code == 201 and r.json()["grievance_id"] != gid
    assert updates(app, gid)[0].moved_to == r.json()["grievance_id"]
    assert c.get(f"/api/grievances/{gid}", headers=auth("D001")).json()["citizen_updates"] == []
    assert c.post("/api/grievances", json={**body, "different": True}, headers=ANON).status_code == 409  # once


def test_urgent_raises_the_priority_from_the_new_fact_and_the_department_has_to_answer(one):
    c, app, gid = one
    old, due = case(app, gid).adaptive_score, case(app, gid).due_at
    r = post(c, gid, "updates", phone=FIRST, kind="urgent", reason="near_site", text="Children walk to the school here")
    assert r.status_code == 201 and r.json()["urgent"] is True and r.json()["emergency"] is False
    assert case(app, gid).adaptive_score > old and case(app, gid).due_at == due
    said = ledger(app, "PRIORITY_RECALCULATED")[-1]["reasoning_summary"]
    assert f"{old:g} to " in said and "recommendation" in alerts(app, "citizen_urgent")[0].message
    assert row(c, gid)["urgent"] is True and len(alerts(app, "citizen_urgent")) == 1
    later(app, 5)
    later(app, 6)
    assert len(alerts(app, "urgent_unanswered")) == 1  # the supervisor is told once


def test_an_answer_in_time_ends_it(one):
    c, app, gid = one
    uid = post(c, gid, "updates", phone=FIRST, kind="urgent", reason="worse", text="The hole is twice as big").json()["id"]
    assert c.post(f"/api/grievances/{gid}/updates/{uid}/reply", json={"text": "We come today"}, headers=auth("D002")).status_code == 403
    assert c.post(f"/api/grievances/{gid}/updates/{uid}/reply", json={"text": "We come today"}, headers=auth("D001")).status_code == 200
    assert row(c, gid)["urgent"] is False and "We come today" in mails(app, "update_answered")[0].body_redacted
    later(app, 5)
    assert alerts(app, "urgent_unanswered") == []


def test_urgent_counts_once_a_day_unless_there_is_a_new_fact_and_the_words_are_kept(one):
    c, app, gid = one
    say = lambda reason, text="Please hurry": post(c, gid, "updates", phone=FIRST, kind="urgent", reason=reason, text=text).json()  # noqa: E731
    assert say("worse")["urgent"] is True
    score = case(app, gid).adaptive_score
    again = say("worse", "Please hurry, again")
    assert again["urgent"] is False and again["why"] == "once_a_day" and case(app, gid).adaptive_score == score
    assert say("near_site")["urgent"] is True
    assert len(updates(app, gid)) == 3


def test_an_emergency_marks_the_existing_case_also_beyond_the_limit(one):
    c, app, gid = one
    for _ in range(2):
        post(c, gid, "updates", phone=FIRST, kind="urgent", reason="worse", text="Please hurry")
    r = post(c, gid, "updates", phone=FIRST, kind="details", text="A man fell in and is unconscious and bleeding")
    assert r.json()["emergency"] is True and "108" in r.json()["banner"] and "112" in r.json()["banner"]
    g = case(app, gid)
    assert g.emergency and g.priority == "CRITICAL" and count(app) == 1 and len(alerts(app, "emergency")) == 1


def test_a_repeat_with_an_emergency_marks_the_existing_case(one):
    c, app, gid = one
    r = send(c, text="My father is bleeding, he fell in the pothole on the main road of Loha")
    assert r.status_code == 200 and r.json()["emergency"] is True and case(app, gid).emergency and count(app) == 1


def test_danger_to_life_waits_for_nothing_not_even_for_finding_the_case(one):
    """Nobody asks the model then, so the kind of problem is not known yet: an urgent case of its own, at once."""
    c, app, gid = one
    r = send(c, text="Somebody is unconscious in the pothole on the main road of Loha")
    assert r.status_code == 201 and case(app, r.json()["grievance_id"]).emergency


def test_many_new_cases_from_one_phone_are_accepted_and_grouped_for_the_supervisor(ctx, monkeypatch):
    c, app = ctx
    ids = [send(c, different=True).json()["grievance_id"] for _ in range(7)]
    assert len(set(ids)) == 7
    [a] = alerts(app, "many_cases")
    assert ids[0] in a.message and FIRST not in a.message


def test_drafts_of_one_session_are_limited_but_never_an_emergency(ctx):
    c, app = ctx
    most = app.state.domain.same_problem.drafts_per_session
    app.state.draft_counts["busy"] = [__import__("time").monotonic()] * most
    r = c.post("/api/intake/draft", json={"session_id": "busy", "text": "Potholes near Loha"}, headers=ANON)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "slow_down"
    assert c.post("/api/intake/draft", json={"session_id": "busy", "text": "he is unconscious, help"}, headers=ANON).status_code == 200


def test_confidential_cases_never_match_and_need_the_code(ctx):
    c, app = ctx
    a = send(c, text="A man harasses me on the main road of Loha").json()
    b = send(c, text="A man harasses me on the main road of Loha")
    assert b.status_code == 201 and same(c, FIRST, "A man harasses me on the main road of Loha")[1] is None
    gid = a["grievance_id"]
    assert post(c, gid, "updates", phone=FIRST, kind="details", text="He came again").status_code == 403
    assert post(c, gid, "updates", case_token=a["case_token"], kind="details", text="He came again").status_code == 201
    assert public(c, gid)["people"] is None and row(c, gid)["people"] is None
