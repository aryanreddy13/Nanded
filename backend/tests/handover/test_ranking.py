"""Which department a complaint belongs to, by category, words, earlier cases and area. No AI call."""
from types import SimpleNamespace

from app.core.ranking import Guess, rank, shown, winner
from app.domain.loader import load_domain
from tests.rules.helpers import ROOT

D = load_domain("district", ROOT)


def g(text="", category=None, taluka="Loha"):
    return SimpleNamespace(category_id=category, english_text=text, description_redacted=text, taluka=taluka)


def past(category, similarity):
    return SimpleNamespace(category_id=category, similarity=similarity)


def test_every_department_is_ranked_and_the_category_master_decides():
    rows = rank(D, g("the streetlight pole and the transformer", "C001"), [], [past("C009", 0.99)], 0.3)
    assert {r.department_id for r in rows} == set(D.departments) and rows[0].department_id == "D001" and winner(D, rows).category_id == "C001"


def test_the_first_guess_beats_the_other_likely_ones():
    rows = rank(D, g(), [Guess(category_id="C003", confidence=0.6, first=True), Guess(category_id="C001", confidence=0.6, first=False)], [], 0.3)
    assert [r.department_id for r in rows[:2]] == ["D002", "D001"] and winner(D, rows).department_id == "D002"


def test_words_alone_are_enough_and_nothing_is_not():
    assert winner(D, rank(D, g("streetlight pole broken"), [], [], 0.3)).department_id == "D005"
    assert winner(D, rank(D, g("it is odd"), [], [], 0.3)) is None and shown(rank(D, g("it is odd"), [], [], 0.3)) == []


def test_one_hardly_similar_earlier_case_decides_nothing():
    assert winner(D, rank(D, g("it is odd"), [], [past("C008", 0.31)], 0.3)) is None
    assert winner(D, rank(D, g("it is odd"), [], [past("C008", 0.95), past("C008", 0.9)], 0.3)).department_id == "D003"


def test_the_reasons_name_each_signal():
    top = rank(D, g("streetlight pole"), [Guess(category_id="C009", confidence=0.5, first=True)], [past("C009", 0.8)], 0.3)[0]
    assert top.department_id == "D005" and len(top.reasons) == 3 and set(top.parts) == {"category", "asset", "history", "workload"}


def test_each_kind_of_work_has_its_own_weights_and_scores_go_to_100():
    a = D.assignment
    assert a.weights_for("C003").asset > a.weights_for("C001").asset >= a.weights.asset and a.profile_of("C022") == "default"
    for name, p in a.profiles.items():
        assert abs(sum(p.weights.model_dump().values()) - 1) < 1e-6, name
    top = rank(D, g("streetlight pole", "C009"), [], [past("C009", 1.0)], 0.3)[0]
    assert 70 <= top.score <= 100 and top.profile and top.weights_version == a.version and round(sum(top.parts.values())) == round(top.score)


def test_weights_that_do_not_add_up_are_refused():
    import pytest
    from app.domain.models import AssignmentWeights
    with pytest.raises(ValueError):
        AssignmentWeights(category=0.9, asset=0.9, history=0, workload=0)


def test_a_department_without_authority_in_the_place_is_no_candidate():
    dep = D.departments["D005"].model_copy(update={"jurisdiction_talukas": ("Kinwat",)})
    dom = D.model_copy(update={"departments": {**D.departments, "D005": dep}})
    assert "D005" not in {r.department_id for r in rank(dom, g("streetlight pole"), [], [], 0.3)}


def test_a_full_department_scores_lower_but_work_never_overrules_the_kind_of_problem():
    free, full = (rank(D, g("", "C001"), [], [], 0.3, load=x)[0] for x in ({}, {"D001": 1.5}))
    assert free.score > full.score and full.department_id == "D001"
