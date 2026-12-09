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


def test_english_text_falls_back_to_english_input_when_llm_down():
    d = build_draft("Big potholes near Loha bus stand for weeks", "en", DOMAIN, FakeLLM({}, raise_error=LLMError("quota")))
    assert d.english_text == d.description


def test_english_text_empty_for_non_english_when_llm_down():
    d = build_draft("लोहा बस स्टँडजवळ रस्त्यावर मोठे खड्डे आहेत", "mr", DOMAIN, FakeLLM({}, raise_error=LLMError("quota")))
    assert d.english_text == ""
