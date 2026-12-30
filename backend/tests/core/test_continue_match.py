"""Which unfinished complaint a caller means, by kind of problem, words and place."""
from pathlib import Path

import pytest

from app.agents.nodes.intake import CategoryOption, DraftOut, Location
from app.core import continue_match as cm
from app.domain.loader import load_domain


@pytest.fixture(scope="module")
def domain():
    return load_domain("district", Path(__file__).resolve().parents[3])


def draft(cid=None, english="", raw="", taluka=None):
    return DraftOut.model_construct(category_suggestion=None, category_guess=CategoryOption(category_id=cid, label="x") if cid else None,
                                    other_guesses=[], english_text=english, raw_text=raw, location=Location(taluka=taluka))


def pair(domain):
    """Two kinds of one main category, and one of another."""
    cats = list(domain.categories.values())
    a, b = next((x, y) for x in cats for y in cats if x is not y and x.category == y.category)
    return a.category_id, b.category_id, next(c.category_id for c in cats if c.category != a.category)


def test_neighbouring_kinds_of_one_problem_fit_and_other_problems_do_not(domain):
    a, b, other = pair(domain)
    assert cm.score(draft(a), None, "", draft(a), domain) > cm.score(draft(b), None, "", draft(a), domain) > 0
    assert cm.score(draft(other), None, "", draft(a), domain) == 0


def test_a_problem_without_a_category_is_found_by_its_words(domain):
    saved = draft(english="the street light is not working in Loha", taluka="Loha")
    assert cm.score(draft(english="Street light complaint was left incomplete."), None, "", saved, domain)
    assert not cm.score(draft(english="My call about Loha was cut"), "Loha", "Loha complaint", saved, domain)  # a place is not a problem
    assert not cm.score(draft(english="the street light"), "Mukhed", "", saved, domain)


def test_hindi_words_are_whole_words(domain):
    saved = draft(raw="हमारे यहां बिजली का खंभा टूटा है")
    assert cm.score(draft(), None, "बिजली वाली शिकायत थी", saved, domain)
    assert not cm.score(draft(), None, "हमारे यहां शिकायत है", saved, domain)
    assert not cm.says_something(draft(), "मेरी शिकायत थी, कॉल कट गया")
