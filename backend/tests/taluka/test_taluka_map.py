"""The Taluka Head's map of departments: who may see it, how near a department stands, and what each link rests on."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from app.core import taluka_map as tm
from app.db.models import AssetConnection, DepartmentTask, Grievance, InfrastructureAsset, TaskTransfer
from tests.auth import auth
from tests.rules.helpers import add_case, files, rows, send
from tests.rules.test_two_servers import until
from tests.tasks.helpers import burst, finish, move, ok, plan

NOW = datetime.now(timezone.utc)
AGO = lambda days: NOW - timedelta(days=days)  # noqa: E731
ROAD, WATER, LIGHT = "D001", "D002", "D005"


def get(c, path="map", officer=None, code=200, **q):
    r = c.get(f"/api/taluka/{path}", params=q, **({"headers": auth(officer)} if officer else {}))
    assert r.status_code == code, r.text
    return r.json()


def node(m, d):
    return next(n for n in m["departments"] if n["department_id"] == d)


def link(m, a, b, kind):
    found = [x for x in m["links"] if {x["a"], x["b"]} == {a, b} and x["type"] == kind]
    assert len(found) <= 1
    return found[0] if found else None


def joint(c, app, n=1, start=900):
    for i in range(n):
        gid = f"NND-2026-{start + i:06d}"
        burst(app, gid, submitted=AGO(3 + 10 * i), locality=f"Place {i}")
        ok(plan(c, gid))
        yield gid


# who -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["map", "departments/D002", "links/dependency~D001~D002"])
def test_only_a_taluka_head_may_see_it(live, path):
    c, _ = live
    for officer in ("D001-O2", "D002-O1", "D001-S1", "D020-O1"):  # officer, two other supervisors, a senior
        body = get(c, path, officer=officer, code=403)
        assert set(body) == {"detail"}
    assert c.get(f"/api/taluka/{path}", headers={"Authorization": ""}).status_code == 401


def test_the_head_is_named_by_the_configuration_and_only_for_their_talukas(live):
    c, app = live
    d = app.state.domain
    other = d.officers["D002-O1"].model_copy(update={"head_of_talukas": ("Loha",)})
    d.officers["D002-O1"] = other
    try:
        seen = get(c, officer="D002-O1")
        assert seen["talukas"] == ["Loha"] and seen["taluka"] is None
        get(c, officer="D002-O1", taluka="Nanded", code=403)
        add_case(app, "NND-2026-000500", "C003", "Nanded", submitted=AGO(2), officer="D002-O2")
        assert node(get(c, officer="D002-O1"), WATER)["active_cases"] == 0  # nothing of another taluka, not even a number
    finally:
        d.officers["D002-O1"] = other.model_copy(update={"head_of_talukas": ()})


# what ----------------------------------------------------------------------------------------------------------------

def test_every_department_is_there_without_any_record(live):
    c, app = live
    m = get(c)
    assert {n["department_id"] for n in m["departments"]} == set(app.state.domain.departments)
    assert all(n["score"] is None and n["orbit"] == "outer" and not n["enough_data"] for n in m["departments"])
    assert [x for x in m["links"] if x["type"] != "history"] == []


def test_departments_of_a_new_policy_appear_by_themselves(live):
    c, app = live
    assert send(c, "apply", 2, files("V2")).status_code == 200
    assert "D021" in {n["department_id"] for n in get(c)["departments"]}


def test_the_score_is_the_weighted_sum_of_shares_of_own_work(live):
    c, app = live
    for _ in joint(c, app, 3):
        pass
    m = get(c)
    w = node(m, WATER)
    assert w["enough_data"] and w["incidents"] == 3
    assert w["factors"]["involvement"]["points"] == 100 and w["factors"]["dependency"]["points"] == 100
    assert w["factors"]["shared"]["points"] == 0 and w["factors"]["handoff"]["points"] == 0
    assert w["score"] == 55 and w["orbit"] == "middle"  # .30 x 100 + .25 x 100
    assert m["weights"] == {"involvement": .30, "shared": .25, "dependency": .25, "handoff": .20}


def test_more_cases_alone_do_not_bring_a_department_nearer(live):
    c, app = live
    for _ in joint(c, app, 3):
        pass
    before = node(get(c), WATER)["score"]
    for i in range(12):
        add_case(app, f"NND-2026-0070{i:02d}", "C003", submitted=AGO(5 + 9 * i), officer="D002-O2", locality=f"Elsewhere {i}")
    m = get(c)
    assert node(m, WATER)["score"] < before and node(m, WATER)["incidents"] == 15


def test_ten_reports_of_one_leak_are_one_incident(live):
    c, app = live
    for i in range(10):
        add_case(app, f"NND-2026-0080{i:02d}", "C003", submitted=AGO(2) + timedelta(minutes=i), officer="D002-O2")
    n = node(get(c), WATER)
    assert (n["incidents"], n["active_cases"], n["enough_data"]) == (1, 10, False)


def test_too_little_is_said_and_not_scored(live):
    c, app = live
    [_] = joint(c, app)
    n = node(get(c), WATER)
    assert n["score"] is None and n["incidents"] == 1 and n["needed"] == app.state.domain.taluka_map.min_incidents


# links ---------------------------------------------------------------------------------------------------------------

def test_a_dependency_is_solid_and_has_a_direction(live):
    c, app = live
    [gid] = joint(c, app)
    x = link(get(c), ROAD, WATER, "dependency")
    assert (x["style"], x["from"], x["to"], x["count"], x["open"]) == ("solid", ROAD, WATER, 1, 1)  # the road waits for the water
    finish(c, f"{gid}-T1")
    after = link(get(c), ROAD, WATER, "dependency")
    assert (after["count"], after["open"]) == (1, 0) and after["weight"] < x["weight"]


def test_joint_work_names_every_department(live):
    c, app = live
    [gid] = joint(c, app)
    m = get(c)
    x = link(m, WATER, LIGHT, "joint")
    assert x["style"] == "dashed" and set(x["departments"]) == {ROAD, WATER, LIGHT}
    d = get(c, f"links/{x['id']}")
    assert {p["department_id"] for p in d["departments"]} == {ROAD, WATER, LIGHT} and all(p["part"] for p in d["departments"])
    assert [r["grievance_id"] for r in d["cases"]] == [gid] and {t["task_id"] for t in d["tasks"]} == {f"{gid}-T{i}" for i in (1, 2, 3)}
    assert "description" not in str(d) and "burst" not in str(d)  # nothing a citizen wrote


def test_hand_offs_become_a_link_when_they_repeat(live):
    c, app = live
    [gid] = joint(c, app)
    ok(move(c, f"{gid}-T2", ROAD))
    assert link(get(c), ROAD, LIGHT, "handoff") is None
    with Session(app.state.engine) as s:
        s.add(TaskTransfer(task_id=f"{gid}-T2", grievance_id=gid, from_department_id=LIGHT, to_department_id=ROAD, reason="again", outcome="moved", by="x", at=NOW))
        s.commit()
    x = link(get(c, taluka="Nanded"), ROAD, LIGHT, "handoff")
    assert (x["from"], x["to"], x["count"], x["style"]) == (LIGHT, ROAD, 2, "dashed")
    assert get(c, f"links/{x['id']}", taluka="Nanded")["handoffs"] == [{"from": LIGHT, "to": ROAD, "count": 2, "last_at": get(c, f"links/{x['id']}", taluka="Nanded")["handoffs"][0]["last_at"]}]


def shared(app, n=2):
    for i in range(n):
        at = dict(lat=19.10 + i / 10, lon=77.30, submitted=AGO(20 + 30 * i))
        add_case(app, f"NND-2026-0091{i:02d}", "C003", officer="D002-O2", locality=f"Spot {i}", **at)
        add_case(app, f"NND-2026-0092{i:02d}", "C003", officer="D002-O2", locality=f"Spot {i}", **at)  # the same leak, told twice
        add_case(app, f"NND-2026-0093{i:02d}", "C001", locality=f"Spot {i}", **at)


def test_problems_at_the_same_spot_are_shared_and_counted_once(live):
    c, app = live
    shared(app)
    x = link(get(c), ROAD, WATER, "shared")
    assert (x["style"], x["count"], x["confirmed"]) == ("dashed", 2, 0)  # two spots, not four pairs of reports
    d = get(c, f"links/{x['id']}")
    assert {k["category_id"] for k in d["categories"]} == {"C001", "C003"} and d["reports"] == 6 and d["incidents"] == 2 and "estimate" in d["why"]


def test_the_same_taluka_alone_is_no_link(live):
    c, app = live
    for i in range(4):
        add_case(app, f"NND-2026-0094{i:02d}", "C003", officer="D002-O2", locality=f"North {i}", submitted=AGO(10 + i * 8))
        add_case(app, f"NND-2026-0095{i:02d}", "C001", locality=f"South {i}", submitted=AGO(10 + i * 8))
    assert [x for x in get(c)["links"] if x["type"] != "history"] == []


def test_an_incident_linked_by_a_person_counts_from_the_first(live):
    c, app = live
    add_case(app, "NND-2026-000961", "C003", officer="D002-O2", submitted=AGO(5), incident_id="INC-1", locality="A")
    add_case(app, "NND-2026-000962", "C001", submitted=AGO(5), incident_id="INC-1", locality="B")
    x = link(get(c), ROAD, WATER, "shared")
    assert (x["count"], x["confirmed"]) == (1, 1)


def test_infrastructure_needs_a_verified_connection(live):
    c, app = live
    with Session(app.state.engine) as s:
        for i, kind in (("P1", "water_pipeline"), ("R1", "road"), ("R2", "road")):
            s.add(InfrastructureAsset(id=i, domain="district", kind=kind, name=i, taluka="Nanded"))
        s.add(AssetConnection(from_asset_id="P1", to_asset_id="R1", relation="RUNS_UNDER", verified=True))
        s.add(AssetConnection(from_asset_id="P1", to_asset_id="R2", relation="RUNS_UNDER", verified=False))
        s.commit()
    x = link(get(c), ROAD, WATER, "resource")
    assert x["count"] == 1 and [a["name"] for a in get(c, f"links/{x['id']}")["assets"]] == ["P1", "R1"]


def test_the_past_only_gives_a_dotted_line(live):
    c, app = live
    past = [x for x in get(c)["links"] if x["type"] == "history"]
    assert past and all(x["style"] == "dotted" for x in past)
    assert "potential" in get(c, f"links/{past[0]['id']}")["why"].lower()


def test_old_work_leaves_the_window(live):
    c, app = live
    [gid] = joint(c, app)
    for t in (f"{gid}-T1", f"{gid}-T3", f"{gid}-T2"):
        finish(c, t)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.status, g.closed_at, g.submitted_at = "CLOSED", AGO(100), AGO(120)
        s.add(g)
        for t in s.query(DepartmentTask).filter_by(grievance_id=gid):
            t.created_at = t.completed_at = AGO(110)
            s.add(t)
        s.commit()
    app.state.taluka_maps.clear()
    assert link(get(c, days=180), ROAD, WATER, "dependency") and not link(get(c, days=90), ROAD, WATER, "dependency")
    assert len(rows(app, DepartmentTask)) == 3
    get(c, days=77, code=422)


def test_confidential_cases_are_only_counted(live):
    c, app = live
    [gid] = joint(c, app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.sensitive = True
        s.add(g)
        s.commit()
    app.state.taluka_maps.clear()
    m = get(c)
    assert m["left_out"] == 1 and gid not in str(m) and link(m, ROAD, WATER, "dependency") is None


def test_the_panel_of_a_department(live):
    c, app = live
    [gid] = joint(c, app)
    d = get(c, f"departments/{ROAD}")
    assert [x["department_id"] for x in d["depends_on"]] == [WATER] and d["depended_on_by"] == []
    assert [t["task_id"] for t in d["pending_tasks"]] == [f"{gid}-T3"] and d["pending_tasks"][0]["waits_for"] == [f"{gid}-T1"]
    assert {x["other"] for x in d["links"] if x["type"] != "history"} == {WATER, LIGHT}
    assert d["recent"] and d["recent"][0]["grievance_id"] == gid
    get(c, "departments/D999", code=404)
    get(c, "links/joint~D001~D002~x", code=404)


def test_recurring_places_are_those_of_extension_06(live):
    c, app = live
    for i, days in enumerate((60, 30, 2)):
        add_case(app, f"NND-2026-00097{i}", "C003", officer="D002-O2", submitted=AGO(days))
    mine = get(c, f"departments/{WATER}")["hotspots"]
    theirs = c.get("/api/ext06/hotspots").json()
    assert [(h["hotspot_id"], h["incidents"], h["classification"]) for h in mine] == [(h["hotspot_id"], h["distinct_incident_count"], h["classification"]) for h in theirs]


def test_it_reads_only_and_is_kept_until_something_happens(live, monkeypatch):
    c, app = live
    [gid] = joint(c, app)
    n, real = [], tm.collect
    monkeypatch.setattr(tm, "collect", lambda *a, **k: n.append(1) or real(*a, **k))
    app.state.taluka_maps.clear()
    before = [x.model_dump() for x in rows(app, DepartmentTask)]

    def settled():  # the background sender still writes to the ledger for a moment
        n.clear()
        return bool(get(c)) and not n

    assert until(settled)
    one, two = get(c), get(c)
    assert one == two and n == [] and one["updated_at"]
    assert [x.model_dump() for x in rows(app, DepartmentTask)] == before
    finish(c, f"{gid}-T1")
    assert link(get(c), ROAD, WATER, "dependency")["open"] == 0 and n


def test_the_number_of_queries_does_not_grow_with_the_cases(live):
    from sqlalchemy import event
    c, app = live
    seen, me = [], threading.get_ident()
    event.listen(app.state.engine, "before_cursor_execute", lambda *a: seen.append(a[2]) if threading.get_ident() == me else None)

    def count():
        seen.clear()
        with Session(app.state.engine) as s:
            data = tm.collect(s, app.state.domain, ("Nanded",), 180, NOW)
        return len(seen), len(data.cases)

    few, _ = count()
    for _ in joint(c, app, 6):
        pass
    assert count() == (few, 6) and few <= 15
