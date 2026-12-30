"""Places a citizen can name: every Maharashtra taluka, not only the ones the portal's officers cover."""
import csv
import json

import pytest

from app.agents.nodes.intake import build_draft, reply_in
from app.domain.loader import load_domain
from app.insights.silent_zones import _taluka_centroids
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from tests.agents.test_intake import DOMAIN, ROOT, llm_draft

HOME = {t for d in DOMAIN.departments.values() for t in d.jurisdiction_talukas}


def said(text, lang="en", prev=None, **llm):
    """A turn in which the model names no place unless told to."""
    out = llm_draft(**{"taluka": None, "locality": None, **llm})
    return build_draft(text, lang, DOMAIN, FakeLLM({IntakeDraftLLM: [out]}), session_draft=prev and prev.model_dump())


def test_all_358_talukas_and_mumbai_are_known():
    assert len({p.district for p in DOMAIN.places}) == 36
    assert len(DOMAIN.places) == 359  # 358 talukas; Mumbai City district has none, so the city itself is listed
    assert len({p.id for p in DOMAIN.places}) == 359
    assert HOME <= {p.id for p in DOMAIN.places}


@pytest.mark.parametrize("text,lang,expected", [
    ("Potholes on the main road in Mumbai", "en", "Mumbai City"),
    ("मुंबई में सड़क पर बहुत गड्ढे हैं", "hi", "Mumbai City"),
    ("मुंबईत रस्त्यावर खूप खड्डे आहेत", "mr", "Mumbai City"),
    ("Street light broken in Andheri, Mumbai", "en", "Andheri"),
    ("नाशिकमध्ये पाणी येत नाही", "mr", "Nashik"),
    ("पुणे", "hi", "Pune City"),
    ("Water leak in Aurangabad city", "en", "Chhatrapati Sambhajinagar"),
    ("मूल तालुक्यात रस्ता खराब आहे", "mr", "Mul"),
    ("Garbage in Loha", "en", "Loha"),
    ("पुण्यात रस्त्यावर कचरा पडला आहे", "mr", "Pune City"),
    ("साताऱ्यातील रस्ता खराब आहे", "mr", "Satara"),
    ("धुळ्याच्या बाजारात कचरा आहे", "mr", "Dhule"),
])
def test_a_place_anywhere_in_maharashtra_is_accepted(text, lang, expected):
    d = said(text, lang)
    assert d.location.taluka == expected
    assert "taluka" not in d.missing_details and not d.out_of_jurisdiction


@pytest.mark.parametrize("text,lang", [
    ("माझे मूल आजारी आहे, दवाखान्यात डॉक्टर नाही", "mr"),
    ("शिवाजी नगर भागात कचरा साचला आहे", "mr"),
    ("पोलीस ठाणे तक्रार घेत नाही", "mr"),
    ("My pen and papers were taken at the office", "en"),
    ("A man is following me and the water is dirty", "en"),
])
def test_ordinary_words_are_not_read_as_places(text, lang):
    assert said(text, lang).location.taluka is None


def test_model_answer_outside_the_district_is_accepted():
    assert said("Potholes near the studio", taluka="Mumbai", locality="Chandivali").location.taluka == "Mumbai City"
    d = said("Potholes near the station", taluka="Mumbai", locality="Andheri")
    assert d.location.taluka == "Andheri"


def test_a_name_shared_by_two_districts_is_asked_not_guessed():
    d = said("Road broken in Karjat taluka", taluka="Karjat")
    assert d.location.taluka is None and d.missing_details == ["taluka"]
    assert [o.id for o in d.taluka_options[:2]] == ["Karjat (Ahilyanagar)", "Karjat (Raigad)"]
    picked = said("Karjat (Raigad)", prev=d)
    assert picked.location.taluka == "Karjat (Raigad)" and picked.ready_to_confirm


def test_a_shared_name_is_settled_by_its_district():
    assert said("Road broken in Karjat, Raigad district").location.taluka == "Karjat (Raigad)"
    assert said("मालेगाव, नाशिक येथे पाणी नाही", "mr").location.taluka == "Malegaon (Nashik)"


def test_picking_from_the_list_replaces_an_earlier_guess():
    d = said("Garbage in Loha")
    assert said("Andheri", prev=d).location.taluka == "Andheri"


def test_options_come_with_the_first_question_home_talukas_first_and_grouped():
    d = said("Potholes on the main road", "hi")
    assert len(d.taluka_options) == 359
    assert {o.id for o in d.taluka_options[:16]} == HOME
    mumbai = next(o for o in d.taluka_options if o.id == "Mumbai City")
    assert mumbai.label == "मुंबई शहर (Mumbai City)" and mumbai.group.startswith("मुंबई शहर")


def test_citizen_outside_the_district_is_told_who_will_handle_it():
    d = said("Potholes on the main road in Mumbai")
    assert d.ready_to_confirm and d.outside_area
    assert "Nanded" in d.reply_text and "Mumbai City" in d.reply_text and "supervisor" in d.reply_text
    assert "मुंबई शहर" in reply_in(d, "hi", DOMAIN)
    assert not said("Garbage in Loha").outside_area


def test_unknown_place_offers_the_list_and_loop_stops():
    d = said("Potholes in Hyderabad", taluka="Hyderabad")
    assert d.out_of_jurisdiction and d.allow_unverified_location and d.detected_place == "Hyderabad"
    d2 = said("near Charminar", prev=d, taluka="Hyderabad")
    d3 = said("still there", prev=d2, taluka="Hyderabad")
    assert d3.asked_counts["taluka"] == 2


def test_works_without_the_language_model():
    d = build_draft("मुंबई में सड़क पर गड्ढे हैं", "hi", DOMAIN, FakeLLM({}, raise_error=LLMError("down")))
    assert d.location.taluka == "Mumbai City"


def test_no_false_place_in_any_sample_complaint():
    """Every sample complaint must still land in its own taluka or in none, never in another district."""
    wrong = []
    for item in json.loads((ROOT / "data/test/multilingual_complaints.json").read_text(encoding="utf-8")):
        got = said(item["text"], item["lang"]).location.taluka
        if got and got not in HOME:
            wrong.append((item["id"], got))
    with DOMAIN.history_path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            got = said(row["complaint_text"]).location.taluka
            if got and got not in HOME:
                wrong.append((row["grievance_id"], got))
    assert wrong == []


def test_other_uses_of_talukas_stay_with_the_district():
    centroids, _ = _taluka_centroids(DOMAIN)
    assert set(centroids) == HOME  # 343 more talukas would show up as false "silent zones"


def test_college_domain_has_no_state_talukas():
    college = load_domain("college", ROOT)
    assert college.places == []
    d = build_draft("Food in the mess is bad", "en", college, FakeLLM({IntakeDraftLLM: [llm_draft(
        category_id=next(iter(college.categories)), taluka=None, locality=None)]}))
    assert {o.id for o in d.taluka_options} == {l.taluka for l in college.localities} | {
        t for dep in college.departments.values() for t in dep.jurisdiction_talukas}


def test_the_nearest_taluka_to_a_point():
    from app.agents.places import nearest_taluka
    assert nearest_taluka(19.121, 72.846, DOMAIN) == "Andheri"
    assert nearest_taluka(18.96, 77.14, DOMAIN) == "Loha"
    assert nearest_taluka(28.61, 77.21, DOMAIN) is None  # Delhi: far from every place we know
