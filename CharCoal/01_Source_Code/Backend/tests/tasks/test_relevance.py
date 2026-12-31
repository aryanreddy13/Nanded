"""Which departments a complaint concerns: a configurable, explained recommendation."""
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.loader import load_domain
from app.domain.models import TaskConfig
from tests.rules.helpers import ROOT, add_case
from tests.tasks.helpers import GID, burst


def suggestion(c, gid=GID) -> dict:
    r = c.get(f"/api/grievances/{gid}/tasks/suggestion")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_burst_pipeline_needs_water_then_road_and_electricity_beside_them(live):
    c, app = live
    burst(app)
    s = suggestion(c)
    assert {d["department_id"] for d in s["departments"]} == {"D002", "D005", "D001"}
    first = s["departments"][0]
    assert first["department_id"] == "D002" and first["score"] > 0.9 and first["primary"]
    road = next(d for d in s["departments"] if d["department_id"] == "D001")
    assert road["after"] == ["C003"] and set(road["parts"]) == {"category", "asset", "authority", "history"}
    assert abs(sum(road["parts"].values()) - road["score"]) < 0.01
    assert s["label"] == "recommendation"


def test_a_road_that_only_says_where_it_is_needs_no_road_department(live):
    c, app = live
    text = "The water pipeline is leaking near the main road."
    burst(app, description=text, description_redacted=text, english_text=text)
    assert [d["department_id"] for d in suggestion(c)["departments"]] == ["D002"]


def test_the_weights_come_from_the_configuration(live):
    c, app = live
    burst(app)
    d = app.state.domain
    only = d.tasks.model_copy(update={"weights": d.tasks.weights.model_copy(update={"category": 1.0, "asset": 0.0, "authority": 0.0, "history": 0.0})})
    app.state.domain = d.model_copy(update={"tasks": only})
    assert [x["department_id"] for x in suggestion(c)["departments"]] == ["D002"]


def test_a_suggestion_changes_nothing(live):
    c, app = live
    burst(app)
    suggestion(c)
    assert c.get(f"/api/grievances/{GID}/tasks").json()["tasks"] == []


def test_a_local_rule_decides_the_department(live):
    from tests.rules.helpers import files, send
    c, app = live
    send(c, "apply", 2, files("V2"))
    add_case(app, "NND-2026-000902", category_id="C001", description_redacted="Large pothole", english_text="Large pothole")
    dep = app.state.domain.rule("C001", "Nanded").responsible_department_id
    assert suggestion(c, "NND-2026-000902")["departments"][0]["department_id"] == dep


@pytest.mark.parametrize("bad", [{"weights": {"category": 0.9, "asset": 0.9, "authority": 0, "history": 0}}, {"unchanged_returns": 0},
                                 {"work": {"C001": {"after": ["C003"]}, "C003": {"after": ["C001"]}}}, {"work": {"C001": {"after": ["C404"]}}}])
def test_a_wrong_configuration_does_not_load(bad):
    with pytest.raises(ValidationError):
        TaskConfig(**bad)


@pytest.mark.parametrize("name", ["district", "college"])
def test_both_domains_have_a_valid_configuration(name):
    d = load_domain(name, Path(ROOT))
    assert d.tasks.work and set(d.tasks.work) <= set(d.categories)
