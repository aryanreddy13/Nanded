from pathlib import Path

from app.agents.i18n import t
from app.agents.nodes.intake import build_draft
from app.domain.loader import load_domain
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM

ROOT = Path(__file__).resolve().parents[3]
DOMAIN = load_domain("district", ROOT)
PLAIN = next(c for c in DOMAIN.categories.values() if not c.sensitive)


def llm_draft(**kw):
    base = dict(category_id=PLAIN.category_id, description="Potholes on main road", taluka="Loha", locality="Loha Town",
                urgency="high", language="en", confidence=0.9, summary_en="Potholes on main road", sentiment="frustrated")
    base.update(kw)
    return IntakeDraftLLM(**base)


def test_draft_ready_when_all_required_present():
    d = build_draft("potholes near Loha bus stand", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft()]}))
    assert d.ready_to_confirm and d.missing_details == [] and d.follow_up is None
    assert d.category_suggestion.category_id == PLAIN.category_id
    assert d.category_suggestion.label_kind == "recommendation"


def test_draft_asks_for_missing_taluka_in_marathi():
    d = build_draft("रस्त्यावर खड्डे आहेत", "mr", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality=None, language="mr")]}))
    assert not d.ready_to_confirm and "taluka" in d.missing_details
    assert d.follow_up == t("ask_taluka_noted", "mr", category=d.category_suggestion.label) and d.reply_text == d.follow_up


def test_draft_merges_followup_answer():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality=None), llm_draft(category_id=None, taluka="Loha", locality=None)]})
    first = build_draft("potholes on road", "en", DOMAIN, fake)
    second = build_draft("Loha", "en", DOMAIN, fake, session_draft=first.model_dump())
    assert second.ready_to_confirm
    assert second.category_suggestion.category_id == PLAIN.category_id  # kept from the first turn
    assert second.location.taluka == "Loha"
    assert "potholes on road" in second.raw_text and "Loha" in second.raw_text


def test_llm_sees_redacted_text_only():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft()]})
    build_draft("My name is Ravi Patil, call 9876543210, potholes in Loha", "en", DOMAIN, fake)
    assert "9876543210" not in fake.calls[0]["user"] and "Ravi" not in fake.calls[0]["user"]


def test_unknown_category_from_llm_is_missing():
    d = build_draft("x road", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(category_id="C999")]}))
    assert d.category_suggestion is None and "category" in d.missing_details and not d.ready_to_confirm


def test_taluka_not_in_config_is_missing():
    d = build_draft("x", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(taluka="Atlantis", locality=None)]}))
    assert "taluka" in d.missing_details


def test_locality_fills_taluka():
    d = build_draft("x", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality="Islapur")]}))
    assert d.location.taluka == "Kinwat"


def test_llm_failure_still_lets_citizen_submit_for_human_review():
    d = build_draft("Big potholes near Loha bus stand for weeks", "en", DOMAIN, FakeLLM({}, raise_error=LLMError("quota")))
    assert d.review_hint == "llm_unavailable"
    assert d.category_suggestion is None
    assert d.location.taluka == "Loha"  # deterministic place match from config
    assert d.ready_to_confirm  # description + taluka is enough; a human picks the category (RULE-12)
    assert d.reply_text == t("llm_unavailable", "en")


def test_sensitive_category_flags_shield():
    sens = next(c for c in DOMAIN.categories.values() if c.sensitive)
    d = build_draft("x", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(category_id=sens.category_id)]}))
    assert d.shield


def test_i18n_has_every_key_in_all_languages():
    from app.agents.i18n import load_templates

    templates = load_templates()
    for key, langs in templates.items():
        assert {"mr", "hi", "en"} <= set(langs), key


def test_llm_down_matches_devanagari_taluka_alias():
    from app.config import REPO_ROOT
    from app.domain.loader import load_domain
    from app.llm.base import LLMError
    from app.llm.fake import FakeLLM
    from app.agents.nodes.intake import build_draft

    domain = load_domain("district", REPO_ROOT)
    for text in ["रस्त्यावर मोठे खड्डे आहेत, लोहा तालुका बस स्टँडजवळ", "सड़क पर गड्ढे हैं, हदगांव में"]:
        d = build_draft(text, "mr", domain, FakeLLM({}, raise_error=LLMError("429")))
        assert d.review_hint == "llm_unavailable" and d.location.taluka in ("Loha", "Hadgaon") and d.ready_to_confirm


def test_aliases_are_never_redacted():
    from app.config import REPO_ROOT
    from app.domain.loader import load_domain
    from app.privacy.redact import allowlist_from_domain

    assert "लोहा" in allowlist_from_domain(load_domain("district", REPO_ROOT))


def test_english_text_comes_from_the_same_intake_call():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(language="mr", english_text="Big potholes on the main road near Loha bus stand.")]})
    d = build_draft("लोहा बस स्टँडजवळ रस्त्यावर मोठे खड्डे", "mr", DOMAIN, fake)
    assert d.english_text == "Big potholes on the main road near Loha bus stand."
    assert len(fake.calls) == 1  # no extra LLM call


def test_english_text_is_redacted_even_if_model_echoes_pii():
    d = build_draft("potholes, call me", "en", DOMAIN,
                    FakeLLM({IntakeDraftLLM: [llm_draft(english_text="Potholes. Call 9876543210.")]}))
    assert "9876543210" not in d.english_text


def test_fuzzy_taluka_match_handles_variants():
    for text, expected in [
        ("road broken in Loha taluka", "Loha"),
        ("माझ्या भागात लोहा येथे पाणी नाही", "Loha"),
        ("pothole in Lohaa", "Loha"),
        ("garbage in Ardhapoor", "Ardhapur"),
    ]:
        d = build_draft(text, "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality=None)]}))
        assert d.location.taluka == expected, f"{text} -> {d.location.taluka}"


def test_vague_complaint_asks_category_before_location():
    d = build_draft(
        "health problem",
        "en",
        DOMAIN,
        FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, taluka=None, locality=None, confidence=0.4)]}),
    )
    assert d.missing_details[0] == "category"
    assert d.follow_up == t("choose_subcategory", "en")
    assert len(d.category_options) >= 1


def test_replies_follow_selected_language():
    for selected in ("mr", "hi"):
        d = build_draft(
            "water leak on main road",
            selected,
            DOMAIN,
            FakeLLM({IntakeDraftLLM: [llm_draft(language="en", taluka=None, locality=None)]}),
        )
        assert d.language == selected
        assert d.reply_text == t("ask_taluka_noted", selected, category=d.category_suggestion.label)


def test_hindi_multiturn_health_complaint_reaches_confirmed_draft_in_3_turns():
    health_cat = next(c for c in DOMAIN.categories.values() if "health" in c.category.lower() and not c.identity_hiding)
    fake = FakeLLM({
        IntakeDraftLLM: [
            llm_draft(category_id=None, taluka=None, locality=None, language="hi", confidence=0.3),
            llm_draft(category_id=health_cat.category_id, taluka=None, locality=None, language="hi", confidence=0.9),
            llm_draft(category_id=health_cat.category_id, taluka="Loha", locality=None, language="hi", confidence=0.92),
        ]
    })
    d1 = build_draft("स्वास्थ्य समस्या है", None, DOMAIN, fake)
    assert d1.language == "hi"
    assert len(d1.category_options) >= 1  # family matched -> subcategory chips shown
    d2 = build_draft(health_cat.category_id, "hi", DOMAIN, fake, session_draft=d1.model_dump())
    assert d2.category_suggestion is not None
    d3 = build_draft("लोहा में अस्पताल बंद है", "hi", DOMAIN, fake, session_draft=d2.model_dump())
    assert d3.ready_to_confirm is True
    assert d3.location.taluka == "Loha"


def test_marathi_multiturn_health_complaint_reaches_confirmed_draft_in_3_turns():
    health_cat = next(c for c in DOMAIN.categories.values() if "health" in c.category.lower() and not c.identity_hiding)
    fake = FakeLLM({
        IntakeDraftLLM: [
            llm_draft(category_id=None, taluka=None, locality=None, language="mr", confidence=0.3),
            llm_draft(category_id=health_cat.category_id, taluka="Nanded", locality=None, language="mr", confidence=0.9),
        ]
    })
    d1 = build_draft("आरोग्य तक्रार आहे", None, DOMAIN, fake)
    assert d1.language == "mr"
    assert len(d1.category_options) >= 1
    d2 = build_draft(f"{health_cat.category_id} नांदेड येथे", "mr", DOMAIN, fake, session_draft=d1.model_dump())
    assert d2.ready_to_confirm is True
    assert d2.location.taluka == "Nanded"


def test_emergency_phrase_shows_banner_and_continues():
    for lang, text in [("en", "Severe chest pain near Loha"), ("hi", "सीने में दर्द है लोहा में"), ("mr", "छातीत दुखत आहे लोहा येथे")]:
        d = build_draft(text, lang, DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(language=lang)]}))
        assert d.emergency is True
        assert "108" in (d.emergency_banner or "") and "112" in (d.emergency_banner or "")


def test_repeated_vague_answers_offer_human_review():
    fake = FakeLLM({
        IntakeDraftLLM: [
            llm_draft(category_id=None, taluka=None, locality=None, confidence=0.2),
            llm_draft(category_id=None, taluka=None, locality=None, confidence=0.2),
        ]
    })
    d1 = build_draft("problem", "en", DOMAIN, fake)
    assert d1.asked_counts["category"] == 1
    d2 = build_draft("still problem", "en", DOMAIN, fake, session_draft=d1.model_dump())
    assert d2.asked_counts["category"] == 2
    assert d2.category_options == []  # no unrelated categories: an officer can choose
    assert d2.missing_details == ["taluka"]  # an the right department is found the category


def test_hindi_and_marathi_localise_category_labels_and_chips():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, taluka=None, locality=None, confidence=0.3)]})
    hi_draft = build_draft("स्वास्थ्य समस्या है", "hi", DOMAIN, fake)
    assert hi_draft.category_options
    assert any("\u0900" <= ch <= "\u097f" for ch in hi_draft.category_options[0].label)

    fake_mr = FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, taluka=None, locality=None, confidence=0.3)]})
    mr_draft = build_draft("आरोग्य तक्रार आहे", "mr", DOMAIN, fake_mr)
    assert mr_draft.category_options
    assert any("\u0900" <= ch <= "\u097f" for ch in mr_draft.category_options[0].label)


def test_fast_path_skips_llm_when_category_and_taluka_resolved():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality=None)]})
    d1 = build_draft("potholes on road", "en", DOMAIN, fake)
    assert len(fake.calls) == 1
    # Turn 2 supplies taluka 'Loha' -> deterministic fast path, 0 extra LLM calls
    d2 = build_draft("Loha", "en", DOMAIN, fake, session_draft=d1.model_dump())
    assert d2.ready_to_confirm is True
    assert d2.location.taluka == "Loha"
    assert len(fake.calls) == 1

    # Explicit category chip + known taluka -> 0 LLM calls
    fake2 = FakeLLM({})
    d3 = build_draft(f"{PLAIN.category_id} near Loha", "en", DOMAIN, fake2)
    assert d3.ready_to_confirm is True
    assert len(fake2.calls) == 0


def test_trimmed_prompt_uses_candidate_subcategories_only():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(taluka=None, locality=None)]})
    build_draft("water pipeline leak in village", "en", DOMAIN, fake)
    sys_prompt = fake.calls[0]["system"]
    assert "Water Supply" in sys_prompt
    assert "Animal Husbandry" not in sys_prompt


def test_english_text_falls_back_to_english_input_when_llm_down():
    d = build_draft("Big potholes near Loha bus stand for weeks", "en", DOMAIN, FakeLLM({}, raise_error=LLMError("quota")))
    assert d.english_text == d.description


def test_english_text_empty_for_non_english_when_llm_down():
    d = build_draft("लोहा बस स्टँडजवळ रस्त्यावर मोठे खड्डे आहेत", "mr", DOMAIN, FakeLLM({}, raise_error=LLMError("quota")))
    assert d.english_text == ""


def unsure(**kw):
    return FakeLLM({IntakeDraftLLM: [llm_draft(**{"taluka": None, "locality": None, "confidence": 0.45, "language": "hi", **kw})]})


MISHEARD = "मेरे बिल्डिंग के बाहर खड़े हैं"


def test_an_unsure_category_is_put_to_the_citizen_as_a_yes_or_no():
    d = build_draft(MISHEARD, "hi", DOMAIN, unsure())
    assert d.category_guess.category_id == PLAIN.category_id
    assert d.category_suggestion is None and "category" in d.missing_details and not d.ready_to_confirm
    assert d.category_guess.label in d.reply_text and d.replies[-1].key == "confirm_category"


def test_yes_accepts_the_guess_and_later_turns_keep_it():
    first = build_draft(MISHEARD, "hi", DOMAIN, unsure())
    for yes in ("हाँ", "जी हाँ।", PLAIN.category_id):
        second = build_draft(yes, "hi", DOMAIN, unsure(), session_draft=first.model_dump())
        assert second.category_suggestion.category_id == PLAIN.category_id and second.category_guess is None
        assert second.missing_details == ["taluka"]
        assert second.description == MISHEARD  # the answer is not part of the complaint
    other = next(c for c in DOMAIN.categories if c != PLAIN.category_id)
    third = build_draft("मेरी गली में", "hi", DOMAIN, unsure(category_id=other, confidence=0.9), session_draft=second.model_dump())
    assert third.category_suggestion.category_id == PLAIN.category_id


def test_no_offers_the_other_likely_categories_and_never_the_same_guess_again():
    others = [c.category_id for c in DOMAIN.categories.values()][5:7]
    first = build_draft(MISHEARD, "hi", DOMAIN, unsure(other_category_ids=[*others, "C999", PLAIN.category_id]))
    second = build_draft("नहीं", "hi", DOMAIN, unsure(), session_draft=first.model_dump())
    assert second.category_guess is None and second.category_suggestion is None
    assert [o.category_id for o in second.category_options] == others
    assert "category" not in second.missing_details and second.description == MISHEARD
    third = build_draft("कुछ और है", "hi", DOMAIN, unsure(confidence=0.95), session_draft=second.model_dump())
    assert third.category_guess is None and third.category_suggestion is None


def test_an_unsure_sensitive_guess_already_protects_the_citizen():
    private = next(c for c in DOMAIN.categories.values() if c.sensitive)
    assert build_draft("help me please now", "en", DOMAIN, unsure(category_id=private.category_id)).shield


def test_when_nothing_can_be_guessed_the_question_is_about_the_problem_not_the_category():
    d = build_draft("नमस्ते जी", "hi", DOMAIN, unsure(category_id=None))
    assert d.reply_text == t("ask_problem", "hi")


def test_the_model_is_told_to_guess_and_to_expect_misheard_words():
    fake = unsure()
    build_draft(MISHEARD, "hi", DOMAIN, fake)
    assert "misheard" in fake.calls[0]["system"] and "best guess" in fake.calls[0]["system"]


def test_the_citizen_can_say_a_confident_category_is_wrong():
    first = build_draft("potholes near Loha bus stand", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft()]}))
    assert first.ready_to_confirm
    second = build_draft("no", "en", DOMAIN, FakeLLM(raise_error=LLMError("not needed")), session_draft=first.model_dump())
    assert second.category_suggestion is None and second.ready_to_confirm  # an officer can choose
    assert second.category_options and PLAIN.category_id not in [o.category_id for o in second.category_options]
    assert second.location.taluka == "Loha" and second.review_hint is None


def test_a_category_picked_from_a_photo_is_not_the_complaint_text():
    down = FakeLLM(raise_error=LLMError("not needed"))
    first = build_draft(PLAIN.category_id, "en", DOMAIN, down)
    assert first.category_suggestion.category_id == PLAIN.category_id
    assert first.description == "" and first.missing_details == ["taluka", "description"] and first.review_hint is None
    second = build_draft("Loha", "en", DOMAIN, down, session_draft=first.model_dump())
    assert second.reply_text == t("ask_description", "en") and PLAIN.category_id not in second.description


NO_PLACE = dict(taluka=None, locality=None)


def test_the_phones_location_answers_the_taluka_question():
    d = build_draft("potholes on our road", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(**NO_PLACE)]}), near="Loha")
    assert d.location.taluka == "Loha" and d.place_from_device and d.ready_to_confirm
    assert "Loha" in d.reply_text and d.taluka_options[0].id == "Loha"  # shown to the citizen, who can change it


def test_a_place_the_citizen_names_wins_over_the_phones_location():
    d = build_draft("potholes near Loha", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(taluka="Loha", locality=None)]}), near="Andheri")
    assert d.location.taluka == "Loha" and not d.place_from_device and d.taluka_options == []


def test_the_citizen_can_change_the_place_taken_from_the_phone():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(**NO_PLACE)]})
    first = build_draft("potholes on our road", "en", DOMAIN, fake, near="Andheri")
    second = build_draft("Loha", "en", DOMAIN, fake, session_draft=first.model_dump(), near="Andheri")
    assert second.location.taluka == "Loha" and not second.place_from_device


def test_the_phones_location_is_kept_while_the_citizen_answers_other_questions():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, confidence=0.1, **NO_PLACE), llm_draft(**NO_PLACE)]})
    first = build_draft("there is a problem here", "en", DOMAIN, fake, near="Loha")
    second = build_draft("the road has potholes", "en", DOMAIN, fake, session_draft=first.model_dump())
    assert second.location.taluka == "Loha" and second.place_from_device and second.ready_to_confirm


def test_the_phones_location_settles_a_name_that_several_districts_share():
    text = "potholes in Karjat"
    llm = lambda: FakeLLM({IntakeDraftLLM: [llm_draft(taluka="Karjat", locality=None)]})
    choices = build_draft(text, "en", DOMAIN, llm()).taluka_options
    assert build_draft(text, "en", DOMAIN, llm(), near=choices[1].id).location.taluka == choices[1].id
    assert build_draft(text, "en", DOMAIN, llm(), near="Loha").location.taluka is None


HEART = "हार्ट अटॅक सारखा वाटतंय"


def test_heart_attack_symptoms_bring_the_emergency_numbers_not_a_list_of_road_problems():
    d = build_draft(HEART, "mr", DOMAIN, FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, confidence=0.1, language="mr", **NO_PLACE)]}))
    assert d.emergency and d.reply_text.startswith(d.emergency_banner)  # spoken as well
    assert "108" in d.reply_text and d.category_options == [] and "category" not in d.missing_details
    from app.agents.nodes.intake import reply_in
    assert "108" in reply_in(d, "en", DOMAIN)


def test_the_emergency_numbers_are_said_once_and_stay_on_screen():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(**NO_PLACE)]})
    first = build_draft("fire near our house", "en", DOMAIN, fake)
    second = build_draft("Loha", "en", DOMAIN, fake, session_draft=first.model_dump())
    assert "108" in first.reply_text and "108" not in second.reply_text and second.emergency_banner


def test_only_likely_categories_are_offered():
    others = [c.category_id for c in DOMAIN.categories.values() if not c.sensitive][3:5]
    d = build_draft("something is wrong here", "en", DOMAIN, FakeLLM({IntakeDraftLLM: [
        llm_draft(category_id=None, other_category_ids=others, confidence=0.2, **NO_PLACE)]}))
    assert [o.category_id for o in d.category_options] == others and "category" not in d.missing_details


def test_an_unknown_category_never_blocks_the_citizen():
    vague = llm_draft(category_id=None, confidence=0.1, locality=None)
    fake = FakeLLM({IntakeDraftLLM: [vague, vague]})
    first = build_draft("strange thing in Loha", "en", DOMAIN, fake)
    second = build_draft("i cannot explain it", "en", DOMAIN, fake, session_draft=first.model_dump())
    assert not first.ready_to_confirm and second.ready_to_confirm and second.category_suggestion is None
    assert "the right department is found" in second.reply_text


def test_after_an_emergency_alert_nothing_is_asked_and_the_model_is_not_waited_for():
    fake = FakeLLM({})
    d = build_draft("heart attack", "en", DOMAIN, fake, urgent="sent")
    assert fake.calls == [] and d.missing_details in ([], ["taluka"]) and d.category_options == []
    assert "108" in d.reply_text and "sent an alert" in d.reply_text
    assert "sent an alert" not in build_draft("heart attack", "en", DOMAIN, fake, urgent="failed").reply_text


def test_a_location_found_later_answers_the_open_question_without_the_model():
    fake = FakeLLM({IntakeDraftLLM: [llm_draft(**NO_PLACE)]})
    first = build_draft("potholes on our road", "en", DOMAIN, fake)
    second = build_draft("", "en", DOMAIN, fake, session_draft=first.model_dump(), near="Loha")
    assert len(fake.calls) == 1 and second.ready_to_confirm and second.location.taluka == "Loha"
    assert second.description == first.description and "Loha" in second.reply_text


def test_a_street_light_is_no_road_problem_and_the_best_fit_comes_first():
    unsure = lambda: FakeLLM({IntakeDraftLLM: [llm_draft(category_id=None, taluka="Nanded", locality=None, confidence=0.2)]})  # noqa: E731
    d = build_draft("the street light outside my building is broken", "en", DOMAIN, unsure())
    assert "Streetlight" in d.category_options[0].label and len(d.category_options) <= 4
    assert "Potholes" in build_draft("there are potholes on the street", "en", DOMAIN, unsure()).category_options[0].label
