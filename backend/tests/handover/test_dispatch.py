"""A new complaint goes straight to the best-scoring department. Only one that fits nowhere goes to the supervisor."""
import json

import pytest
from sqlmodel import Session

from app.db.models import Grievance
from app.llm.base import LLMError
from app.llm.schemas import AuditLLM
from tests.auth import ANON, auth, staff_client
from tests.handover.helpers import audits, file, items, ledger, mails, portal, reads

ODD = "Something is odd here in Loha and I do not know whom to ask"


def fails(system, user):
    raise LLMError("no model")


def one(tmp_path, intake, audit=None, text="Potholes near Loha bus stand", domain="district", unsure_goes_to=None):
    app = portal(tmp_path, intake, audit, domain)
    c = staff_client(app)
    c.__enter__()
    if unsure_goes_to:
        dom = app.state.domain
        app.state.domain = dom.model_copy(update={"assignment": dom.assignment.model_copy(update={"unsure_goes_to": unsure_goes_to})})
    return app, c, file(c, text)


def case(app, gid) -> Grievance:
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def test_a_clear_complaint_goes_to_its_department_without_a_supervisor(tmp_path):
    app, c, gid = one(tmp_path, reads("C001"), audits())
    g = case(app, gid)
    assert (g.status, g.department_id, g.officer_id, g.accepted_at) == ("ASSIGNED", "D001", "D001", None) and g.assigned_at is not None
    assert items(app, gid) == [] and c.get("/api/unidentified").json() == []
    first = json.loads(g.ranking_json)[0]
    assert first["department_id"] == "D001" and first["reasons"] and first["label"] == "recommendation" and len(json.loads(g.ranking_json)) <= 3
    said = ledger(app, gid, "dispatch")[-1]
    assert said["actor"] == "AI_SYSTEM" and "recommendation: 1. D001" in said["reasoning_summary"]
    assert any(m.startswith("officer:D001|") for m in mails(app, gid, "assigned"))
    c.__exit__(None, None, None)


@pytest.mark.parametrize("audit", [audits(confidence=0.2), audits("C003", "D002"), fails])
def test_where_the_configuration_says_so_the_best_department_checks_an_unsure_case(tmp_path, audit):
    app, c, gid = one(tmp_path, reads("C001"), audit, unsure_goes_to="department")
    g = case(app, gid)
    assert (g.status, g.officer_id, g.ai_unsure) == ("ASSIGNED", "D001", True) and items(app, gid) == []
    seen = c.get(f"/api/grievances/{gid}", headers=auth("D001")).json()["handover"]
    assert seen["ai_unsure"] and seen["can"] == ["accept", "transfer"] and seen["ranking"][0]["department_id"] == "D001"
    assert ledger(app, gid, "dispatch")[-1]["decision"] == "ASSIGN_UNSURE"
    c.__exit__(None, None, None)


def test_a_complaint_that_fits_nowhere_waits_for_the_supervisor(tmp_path):
    app, c, gid = one(tmp_path, reads(None, 0.1, ODD), text=ODD)
    g = case(app, gid)
    assert (g.status, g.officer_id) == ("HUMAN_REVIEW", None) and items(app, gid) == [("unidentified", "open")]
    row = c.get("/api/unidentified").json()[0]
    assert row["grievance_id"] == gid and ODD in row["text"] and row["reason"] and row["kind"] == "unidentified"
    assert c.get("/api/unidentified", headers=auth("D001")).status_code == 403
    assert any(m.startswith("officer:SUPERVISOR|") for m in mails(app, gid, "unidentified"))
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D005"})
    assert r.status_code == 422  # the type of problem is needed as well
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D005", "category_id": "C009"})
    assert r.status_code == 200, r.text
    g = case(app, gid)
    assert (g.status, g.officer_id, g.category_id, g.identity_hiding) == ("ASSIGNED", "D005", "C009", False) and items(app, gid) == [("unidentified", "approved")]
    assert c.get("/api/unidentified").json() == [] and (g.due_at - g.submitted_at).days == 5
    assert c.get(f"/api/grievances/{gid}", headers=auth("D005")).json()["handover"]["can"] == ["accept", "transfer"]
    c.__exit__(None, None, None)


@pytest.mark.parametrize("unsure_goes_to", ["supervisor", "department"])
def test_without_the_ai_the_words_still_find_the_department(tmp_path, unsure_goes_to):
    text = "The streetlight pole and transformer near the bus stand of Loha are broken"
    app, c, gid = one(tmp_path, fails, text=text, unsure_goes_to=unsure_goes_to)
    g = case(app, gid)
    if unsure_goes_to == "department":
        assert (g.officer_id, g.ai_unsure) == ("D005", True) and g.category_id in ("C009", "C010"), items(app, gid)
    else:
        row = c.get("/api/unidentified").json()[0]
        assert g.officer_id is None and row["cause"] == "ai_unavailable" and row["guesses"][0]["department_id"] == "D005"
    c.__exit__(None, None, None)


def test_without_the_ai_and_without_known_words_it_is_not_lost(tmp_path):
    app, c, gid = one(tmp_path, fails, text=ODD)
    assert items(app, gid) == [("unidentified", "open")] and "not available" in c.get("/api/unidentified").json()[0]["reason"]
    c.__exit__(None, None, None)


def test_a_place_outside_the_district_goes_to_the_supervisor(tmp_path):
    app, c, gid = one(tmp_path, reads("C001", taluka="Andheri", locality="Andheri"), audits(), text="Potholes in Andheri")
    assert items(app, gid) == [("unidentified", "open")] and case(app, gid).officer_id is None
    c.__exit__(None, None, None)


def test_a_confidential_complaint_goes_straight_to_the_protected_department_and_the_supervisor_knows(tmp_path):
    text = "A man follows girls every evening near the college"
    app, c, gid = one(tmp_path, reads("C017", text=text), text=text)
    g = case(app, gid)
    assert (g.status, g.officer_id, g.sensitive) == ("ASSIGNED", "D017", True) and items(app, gid) == []
    assert any(m.startswith("officer:SUPERVISOR|") for m in mails(app, gid, "confidential_case"))
    assert AuditLLM.__name__ not in [x["schema"] for x in app.state.llm.calls]  # no model reads it again
    assert c.get(f"/api/grievances/{gid}", headers=auth("D001")).status_code == 403
    assert "follows" in c.get(f"/api/grievances/{gid}", headers=auth("D017")).json()["description"]
    assert "follows" not in c.get(f"/api/grievances/{gid}", headers=ANON).text
    c.__exit__(None, None, None)


def test_the_college_works_the_same_way(tmp_path):
    from app.config import Settings
    from app.domain.loader import load_domain
    dom = load_domain("college", Settings().repo_root)
    cat = next(x for x in dom.categories.values() if not (x.sensitive or x.identity_hiding))
    place = next(iter(dom.departments.values())).jurisdiction_talukas[0]
    app, c, gid = one(tmp_path, reads(cat.category_id, taluka=place, locality=None, text="The fan is broken"), audits(cat.category_id, cat.responsible_department_id),
                      text=f"The fan is broken in {place}", domain="college")
    assert case(app, gid).officer_id == cat.responsible_department_id, items(app, gid)
    assert c.post(f"/api/grievances/{gid}/accept", json={}, headers=auth(cat.responsible_department_id, domain="college")).status_code == 200
    c.__exit__(None, None, None)
