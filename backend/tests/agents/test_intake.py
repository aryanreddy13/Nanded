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
    assert d.follow_up == t("ask_taluka", "mr") and d.reply_text == d.follow_up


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


def test_repeated_unknown_location_triggers_chips_and_stops_loop():
    fake = FakeLLM({
        IntakeDraftLLM: [
            llm_draft(taluka="Mumbai", locality="Chandivali"),
            llm_draft(taluka="Mumbai", locality="Chandivali"),
            llm_draft(taluka="Mumbai", locality="Chandivali"),
        ]
    })
    d1 = build_draft("potholes in Chandivali Mumbai", "en", DOMAIN, fake)
    assert d1.out_of_jurisdiction is True
    assert d1.allow_unverified_location is True
    assert len(d1.taluka_options) == 16
    assert d1.asked_counts.get("taluka", 0) == 1

    d2 = build_draft("near Chandivali studio", "en", DOMAIN, fake, session_draft=d1.model_dump())
    assert d2.asked_counts["taluka"] == 2
    assert d2.allow_unverified_location is True
    assert len(d2.taluka_options) == 16
    assert d2.follow_up != t("ask_taluka", "en")

    d3 = build_draft("still Chandivali", "en", DOMAIN, fake, session_draft=d2.model_dump())
    assert d3.asked_counts["taluka"] == 2  # loop guard: never asks > 2 times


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
        assert d.reply_text == t("ask_taluka", selected)


def test_hindi_multiturn_health_complaint_reaches_confirmed_draft_in_3_turns():
    health_cat = next(c for c in DOMAIN.categories.values() if "health" in c.category.lower() and not c.sensitive)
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
    health_cat = next(c for c in DOMAIN.categories.values() if "health" in c.category.lower() and not c.sensitive)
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


def test_repeated_vague_answers_trigger_chips_then_human_review():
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
    assert len(d2.category_options) > 0
    assert d2.allow_human_review_submit is True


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
