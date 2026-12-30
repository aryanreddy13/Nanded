"""Categories an office always treats as sensitive (`always_sensitive`), whatever a category list or a policy update says."""
import json

import httpx
import pytest
from sqlmodel import Session

from app.db.models import Grievance
from app.domain.loader import load_domain, protect
from app.notify.confidential import notify_confidential
from app.notify.pager import Pager
from app.rules.bundle import apply_to, read
from tests.api.test_case_lifecycle import add, ctx  # noqa: F401
from tests.notify.test_confidential import _wait
from tests.rules.helpers import ROOT, files

DISTRICT = {"Sanitation and Waste", "Public Health Services", "Women and Child Welfare", "Public Safety", "District Coordination"}
OPEN = {"Drainage and Flooding", "Disaster Management"}  # flood reports are grouped, which a confidential case never is
COLLEGE = {"Student Safety", "Student Wellbeing", "Student Rights"}


@pytest.mark.parametrize("name,groups", [("district", DISTRICT), ("college", COLLEGE)])
def test_every_problem_of_these_categories_is_sensitive(name, groups):
    d = load_domain(name, ROOT)
    inside = [c for c in d.categories.values() if c.category in groups]
    assert {c.category for c in inside} == groups and all(c.sensitive and not c.auto_resolution_allowed for c in inside)
    assert not d.categories["C001" if name == "district" else "C101"].sensitive


def test_flood_reports_follow_the_category_master():
    cats = [c for c in load_domain("district", ROOT).categories.values() if c.category in OPEN]
    assert {c.category for c in cats} == OPEN and not any(c.sensitive for c in cats)


@pytest.mark.parametrize("version", ["V2", "V3", "V4"])
def test_a_policy_update_cannot_take_it_away(version):
    d = apply_to(load_domain("district", ROOT), read(files(version)), int(version[1]))
    assert all(c.sensitive and not c.auto_resolution_allowed for c in d.categories.values() if c.category in DISTRICT)
    assert d.categories["C017"].identity_hiding and not d.categories["C001"].sensitive


def test_a_name_that_no_category_has_is_reported_and_stops_nothing(caplog):
    cats = load_domain("district", ROOT).categories  # the evaluation may bring a list with other categories
    assert protect(cats, ("Sanitasion",)) == cats and "Sanitasion" in caplog.text


@pytest.mark.parametrize("name,groups", [("district", DISTRICT), ("college", COLLEGE)])
def test_filing_any_of_them_phones_the_supervisor_and_nothing_else_does(ctx, name, groups):  # noqa: F811
    _, app = ctx
    app.state.domain, rung = load_domain(name, ROOT), []
    app.state.pager = Pager("k", httpx.MockTransport(lambda r: rung.append(json.loads(r.content)) or httpx.Response(202, json={})))
    for n, cat in enumerate(app.state.domain.categories.values()):
        gid = f"NS-{n + 1:06d}"
        add(app, category_id=cat.category_id, gid=gid)
        with Session(app.state.engine) as s:
            notify_confidential(app, s.get(Grievance, gid), "filed")
        _wait()
        called = [b for b in rung if b["dedup_key"].endswith(gid)]
        assert bool(called) == (cat.category in groups or cat.identity_hiding), cat.subcategory
        assert all(b["event_action"] == "trigger" and "Pothole" not in json.dumps(b) for b in called)
