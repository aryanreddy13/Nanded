"""Part B: other citizens with the same problem in the same area follow one case."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db.models import CaseFollower, Draft, Grievance, ReviewItem, StatusEvent
from tests.auth import ANON, auth
from tests.same.helpers import FIRST, LAT, LON, alerts, audits, case, count, draft, join, ledger, mails, phone, portal, post, public, reads, reported_done, row, same, send
from tests.same.test_same_citizen import reading


@pytest.fixture
def ctx(tmp_path):
    app = portal(tmp_path, reading, audits())
    with TestClient(app, headers=auth("SUPERVISOR")) as c:
        yield c, app


@pytest.fixture
def main(ctx):
    c, app = ctx
    return c, app, send(c, spot=(LAT, LON)).json()["grievance_id"]


def people_of(app, gid):
    with Session(app.state.engine) as s:
        return list(s.exec(select(CaseFollower).where(CaseFollower.grievance_id == gid)))


def linked(c, app, a, b):
    """The supervisor confirms the suggestion."""
    with Session(app.state.engine) as s:
        item = ReviewItem(kind="dup", grievance_id=b, related_id=a, reason="possible duplicate")
        s.add(item)
        s.commit()
        n = item.id
    r = c.post(f"/api/review/{n}/decision", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    return r.json()["main_case_id"]


# ---------------------------------------------------------------- joining

def test_the_second_person_joins_with_one_tap_and_both_see_one_number(main):
    c, app, gid = main
    d, m = same(c, phone(1), spot=(LAT + 0.002, LON))
    assert (m["kind"], m["sure"], m["grievance_id"], m["people"]) == ("area", True, gid, 1) and m["choices"] == ["same", "help", "different"]
    assert "1 person reported this" in m["text"] and FIRST not in str(m)
    app.state.llm.calls = before = getattr(app.state.llm, "calls", None)
    due, score = case(app, gid).due_at, case(app, gid).adaptive_score
    r = join(c, gid, phone(1), draft_id=d["draft_id"], session_id=f"s-{phone(1)}")
    assert r.status_code == 201 and r.json()["people"] == 2 and r.json()["grievance_id"] == gid and count(app) == 1
    assert getattr(app.state.llm, "calls", None) == before
    assert public(c, gid)["people"] == 2 and row(c, gid)["people"] == 2 and case(app, gid).due_at == due and case(app, gid).adaptive_score >= score
    [f] = people_of(app, gid)
    assert f.words and phone(1) not in str(f) and mails(app, "follower_joined")
    [said] = ledger(app, "JOINED_CASE")
    assert said["actor"] == "HUMAN"


def test_joining_twice_counts_once_and_the_first_citizen_cannot_join_their_own_case(main):
    c, app, gid = main
    assert join(c, gid, phone(1)).status_code == 201
    again = join(c, gid, phone(1), text="Still here")
    assert again.status_code == 200 and again.json()["people"] == 2 and len(people_of(app, gid)) == 1
    own = join(c, gid, FIRST)
    assert own.status_code == 200 and own.json()["first"] is True and own.json()["people"] == 2


def test_who_follows_and_reports_again_gets_the_case_they_follow(main):
    c, app, gid = main
    join(c, gid, phone(1))
    r = send(c, phone(1))
    assert r.status_code == 200 and r.json()["grievance_id"] == gid and public(c, gid)["people"] == 2


def test_only_the_same_kind_in_the_same_area(main):
    c, app, gid = main
    assert same(c, phone(1), spot=(LAT + 0.1, LON))[1] is None
    assert same(c, phone(2), "The bridge on the main road of Loha", spot=(LAT, LON))[1] is None
    assert same(c, phone(3))[1]["grievance_id"] == gid  # no position: taluka and locality


def test_the_position_is_never_stored(main):
    c, app, gid = main
    d, _ = same(c, phone(1), spot=(18.95612345, 77.11912345))
    with Session(app.state.engine) as s:
        g, row_ = s.get(Grievance, gid), s.get(Draft, d["draft_id"])
        assert g.lat is None and g.lon is None and g.area_cell and row_.area_cell
        assert "18.956" not in row_.payload_json + str(g.model_dump()) and "77.119" not in row_.payload_json + str(g.model_dump())
    assert "area_cell" not in str(public(c, gid)) and g.area_cell not in str(c.get("/api/grievances").json())


def test_two_hundred_people_at_once_are_all_counted(main):
    c, app, gid = main
    with ThreadPoolExecutor(16) as pool:
        codes = list(pool.map(lambda n: join(c, gid, phone(n)).status_code, range(1, 201)))
    assert codes == [201] * 200 and public(c, gid)["people"] == 201
    assert c.get("/api/audit-logs/verify").json()["ok"] is True and len(ledger(app, "JOINED_CASE")) == 200


def test_needing_help_makes_a_case_of_its_own_on_top_of_the_queue(main):
    c, app, gid = main
    r = c.post(f"/api/grievances/{gid}/help", json={"phone": phone(1), "language": "en", "text": "We have no food and shelter"}, headers=ANON)
    assert r.status_code == 201 and "112" in r.json()["banner"]
    own = r.json()["grievance_id"]
    g = case(app, own)
    assert g.emergency and g.main_case_id == gid and g.link_kind == "help" and g.priority == "CRITICAL" and public(c, gid)["people"] == 2
    send(c, phone(2), "The lamp on the main road of Loha")
    assert c.get("/api/grievances?sort=people").json()[0]["grievance_id"] == own
    again = c.post(f"/api/grievances/{gid}/help", json={"phone": phone(1), "language": "en"}, headers=ANON)
    assert again.status_code == 200 and again.json()["grievance_id"] == own


def test_a_second_tap_after_a_lost_answer_gives_the_same_result(main):
    c, app, gid = main
    d = draft(c, "tap")
    body = {"draft_id": d["draft_id"], "session_id": "tap"}
    assert join(c, gid, phone(1), **body).json()["joined"] is True
    r = join(c, gid, phone(1), **body)
    assert r.status_code == 200 and r.json()["joined"] is False and len(people_of(app, gid)) == 1
    h = {"draft_id": draft(c, "tap2")["draft_id"], "session_id": "tap2", "language": "en"}  # without a number
    first, again = post(c, gid, "help", **h).json(), post(c, gid, "help", **h).json()
    assert first["new"] and not again["new"] and first["grievance_id"] == again["grievance_id"] and "112" in again["banner"]


def test_the_department_can_sort_by_people(ctx):
    c, app = ctx
    a, b = send(c).json()["grievance_id"], send(c, phone(50), "The bridge on the main road of Loha").json()["grievance_id"]
    join(c, a, phone(1))
    assert [r["grievance_id"] for r in c.get("/api/grievances").json()] == [b, a]
    assert [r["grievance_id"] for r in c.get("/api/grievances?sort=people").json()] == [a, b]


def test_confidential_cases_never_appear_and_cannot_be_joined(ctx):
    c, app = ctx
    gid = send(c, text="A man harasses me on the main road of Loha").json()["grievance_id"]
    assert same(c, phone(1), "A man harasses me on the main road of Loha")[1] is None
    assert join(c, gid, phone(1)).status_code == 404
    assert c.post(f"/api/grievances/{gid}/help", json={"phone": phone(1)}, headers=ANON).status_code == 404
    assert c.post("/api/area-incidents", json={"grievance_id": gid, "title": "Trouble", "radius_m": 500}).status_code == 409


def test_flood_reports_are_open_and_can_be_joined():
    from app.config import REPO_ROOT
    from app.domain.loader import load_domain

    d = load_domain("district", REPO_ROOT)
    assert not d.categories["C008"].sensitive and not d.categories["C027"].sensitive and d.categories["C006"].sensitive


def test_it_works_in_the_college(tmp_path):
    app = portal(tmp_path, lambda s, u: reads("C101", text="No water in the hostel", taluka="Main Campus", locality=None)(s, u), audits("C101", "D001"), "college")
    with TestClient(app, headers=auth("SUPERVISOR", domain="college")) as c:
        taluka = app.state.domain.localities[0].taluka if app.state.domain.localities else None
        app.state.llm._responses[__import__("app.llm.schemas", fromlist=["x"]).IntakeDraftLLM] = reads("C101", text="No water", taluka=taluka, locality=app.state.domain.localities[0].locality)
        gid = send(c, text="No water in the hostel").json()["grievance_id"]
        _, m = same(c, phone(1), "No water in the hostel")
        assert m["grievance_id"] == gid and join(c, gid, phone(1)).json()["people"] == 2


def test_every_list_shows_the_same_number_and_a_citizen_learns_their_role(main):
    from app.citizen_auth import make_citizen_token

    c, app, gid = main
    join(c, gid, phone(1))
    reported_done(app, gid)
    assert [r["people"] for r in c.get("/api/escalations").json()["cases"]] == [2]
    assert [r["people"] for b in c.get("/api/verification/queue").json().values() if isinstance(b, list) for r in b if "cycle_id" in r] == [2]
    st = app.state.settings
    role = lambda tel: c.get(f"/api/grievances/{gid}", headers={"Authorization": f"Bearer {make_citizen_token(tel, st.hmac_secret)[0]}"}).json()["my_role"]  # noqa: E731
    assert (role(FIRST), role(phone(1)), role(phone(2)), public(c, gid)["my_role"]) == ("first", "follower", None, None)


# ---------------------------------------------------------------- linked by the supervisor

def test_two_simultaneous_reports_are_suggested_and_the_earliest_becomes_the_main_case(ctx):
    c, app = ctx
    a, b = send(c).json()["grievance_id"], send(c, phone(1)).json()["grievance_id"]
    assert count(app) == 2 and case(app, b).main_case_id is None  # nothing is linked by itself
    with Session(app.state.engine) as s:
        assert s.exec(select(ReviewItem).where(ReviewItem.kind == "dup")).first() is not None
    assert linked(c, app, b, a) == a
    g = case(app, b)
    assert (g.main_case_id, g.link_kind, g.status != "CLOSED") == (a, "same", True) and public(c, a)["people"] == 2
    seen = public(c, b)
    assert seen["main_case"]["grievance_id"] == a and seen["people"] == 2 and count(app) == 2


def test_a_group_joined_to_another_one_counts_everybody_once(ctx):
    c, app = ctx
    a, b = send(c).json()["grievance_id"], send(c, phone(1)).json()["grievance_id"]
    for n in (2, 3):
        join(c, a, phone(n))
    for n in (3, 4):
        join(c, b, phone(n))
    linked(c, app, a, b)
    assert public(c, a)["people"] == 5  # 0, 1, 2, 3, 4


# ---------------------------------------------------------------- disaster

def test_enough_different_citizens_alert_the_supervisor_once_and_only_they_start_an_area_incident(main):
    c, app, gid = main
    for n in range(1, 4):
        join(c, gid, phone(n))
        join(c, gid, phone(n))
    assert alerts(app, "area_incident") == []
    join(c, gid, phone(4))
    join(c, gid, phone(5))
    assert len(alerts(app, "area_incident")) == 1 and public(c, gid)["area_incident"] is None
    body = {"grievance_id": gid, "title": "Flood in Loha", "radius_m": 8000}
    assert c.post("/api/area-incidents", json=body, headers=auth("D001")).status_code == 403
    a = c.post("/api/area-incidents", json=body)
    assert a.status_code == 201
    near = lambda lat: c.post("/api/area-incidents/near", json={"lat": lat, "lon": LON}, headers=ANON).json()  # noqa: E731
    assert near(LAT + 0.05)[0]["area_title"] == "Flood in Loha" and near(LAT + 0.5) == []
    assert same(c, phone(9), spot=(LAT + 0.05, LON))[1]["grievance_id"] == gid  # the wider area counts
    assert c.post(f"/api/area-incidents/{a.json()['id']}/end", headers=auth("D001")).status_code == 403
    assert c.post(f"/api/area-incidents/{a.json()['id']}/end").status_code == 200 and near(LAT) == []


# ---------------------------------------------------------------- approval

def told(app, gid, template):
    return [m.recipient_ref for m in mails(app, template) if m.grievance_id == gid]


def test_only_the_first_citizen_approves_and_everybody_is_told_once(main):
    c, app, gid = main
    for n in range(1, 4):
        join(c, gid, phone(n), language=["mr", "hi", "en"][n - 1])
    reported_done(app, gid)
    assert len(told(app, gid, "follower_reported")) == 3 and len(set(told(app, gid, "follower_reported"))) == 3
    assert len({m.body_redacted for m in mails(app, "follower_reported")}) == 3  # each in their own language
    for what, more in (("confirm", {}), ("dispute", {"reason": "not at my place"}), ("confirm/code", {})):
        r = post(c, gid, what, phone=phone(1), **more)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "first_citizen_only"
    assert case(app, gid).status == "PROVISIONALLY_CLOSED"
    assert post(c, gid, "confirm", phone=FIRST).status_code == 200
    assert case(app, gid).status == "CLOSED" and len(told(app, gid, "follower_closed")) == 3


def test_still_a_problem_at_my_place_opens_a_linked_case_and_blocks_nothing(main):
    c, app, gid = main
    join(c, gid, phone(1))
    assert post(c, gid, "still", phone=phone(1)).status_code == 409  # nothing was reported yet
    reported_done(app, gid)
    assert post(c, gid, "still", phone=phone(7)).status_code == 403
    r = post(c, gid, "still", phone=phone(1), text="Water is still in my lane")
    own = r.json()["grievance_id"]
    assert r.status_code == 201 and case(app, own).main_case_id == gid and case(app, own).link_kind == "still"
    assert mails(app, "first_still") and alerts(app, "still_a_problem") and own in str(c.get(f"/api/grievances/{gid}").json()["linked_cases"])
    assert post(c, gid, "still", phone=phone(1)).json()["grievance_id"] == own
    assert post(c, gid, "confirm", phone=FIRST).status_code == 200 and case(app, own).status != "CLOSED"


def test_linked_cases_close_with_the_main_case_but_never_one_that_needs_help(main):
    c, app, gid = main
    b = send(c, phone(1)).json()["grievance_id"]
    linked(c, app, gid, b)
    own = c.post(f"/api/grievances/{gid}/help", json={"phone": phone(2)}, headers=ANON).json()["grievance_id"]
    reported_done(app, gid)
    assert post(c, gid, "confirm", phone=FIRST).status_code == 200
    assert case(app, b).status == "CLOSED" and case(app, b).closed_with == gid and case(app, own).status != "CLOSED"
    with Session(app.state.engine) as s:
        assert any(gid in e.note for e in s.exec(select(StatusEvent).where(StatusEvent.grievance_id == b, StatusEvent.to_status == "CLOSED")))
    r = post(c, b, "dispute", phone=phone(1), reason="not solved at my place")
    assert r.status_code == 200, r.text
    assert case(app, b).status == "REOPENED" and case(app, gid).status == "CLOSED"


def test_a_linked_case_cannot_be_reopened_after_the_usual_time(main):
    c, app, gid = main
    b = send(c, phone(1)).json()["grievance_id"]
    linked(c, app, gid, b)
    reported_done(app, gid)
    post(c, gid, "confirm", phone=FIRST)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, b)
        g.closed_at -= timedelta(hours=app.state.domain.dispute_window_hours + 1)
        s.add(g)
        s.commit()
    assert post(c, b, "dispute", phone=phone(1), reason="not solved at my place").status_code == 409


def test_reopening_keeps_one_case_and_its_deadline_and_tells_everybody(main):
    c, app, gid = main
    join(c, gid, phone(1))
    due = case(app, gid).due_at
    reported_done(app, gid)
    assert post(c, gid, "dispute", phone=FIRST, reason="the hole is still there").status_code == 200
    g = case(app, gid)
    assert g.status in ("REOPENED", "ASSIGNED") and g.due_at == due and count(app) == 1 and public(c, gid)["people"] == 2
    assert len(told(app, gid, "follower_reopened") + told(app, gid, "follower_escalated")) == 1


def test_no_answer_goes_to_the_supervisor_and_never_to_a_follower(main):
    from tests.same.test_same_citizen import later

    c, app, gid = main
    join(c, gid, phone(1))
    reported_done(app, gid)
    later(app, app.state.domain.dispute_window_hours + 1)
    assert case(app, gid).status == "PROVISIONALLY_CLOSED" and alerts(app, "verification_required") + alerts(app, "verification_unresponsive")
    assert post(c, gid, "confirm", phone=phone(1)).status_code == 403


def test_followers_move_with_a_transferred_case(main):
    c, app, gid = main
    join(c, gid, phone(1))
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003", "note": "It is a broken pipe"})
    assert r.status_code == 200, r.text
    assert public(c, gid)["people"] == 2 and len(told(app, gid, "follower_moved")) == 1
