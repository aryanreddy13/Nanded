import pytest

from app.privacy.redact import contains_pii, redact
from app.privacy.verhoeff import verhoeff_generate, verhoeff_valid


@pytest.mark.parametrize("text", ["call 9876543210", "call +91 98765 43210", "call 98765-43210", "call +919876543210"])
def test_phone_variants_redacted(text):
    out = redact(text).text
    assert "[PHONE]" in out
    assert "9876" not in out and "3210" not in out


def test_devanagari_digits_redacted():
    out = redact("माझा नंबर ९८७६५४३२१० आहे").text
    assert "[PHONE]" in out
    assert "९८७६" not in out
    assert out.startswith("माझा नंबर") and out.endswith("आहे")


def _aadhaar() -> str:
    base = "23456789012"[:11]
    return base + verhoeff_generate(base)


def test_verhoeff_roundtrip():
    a = _aadhaar()
    assert verhoeff_valid(a)
    bad = a[:-1] + str((int(a[-1]) + 1) % 10)
    assert not verhoeff_valid(bad)


def test_aadhaar_requires_verhoeff():
    a = _aadhaar()
    spaced = f"{a[:4]} {a[4:8]} {a[8:]}"
    assert "[AADHAAR]" in redact(f"my aadhaar is {spaced}").text
    bad = a[:-1] + str((int(a[-1]) + 1) % 10)
    assert redact(f"ref no {bad}").text == f"ref no {bad}"


def test_email_and_vehicle():
    out = redact("mail a.b@x.com, truck MH 26 AB 1234 blocked").text
    assert "[EMAIL]" in out and "[VEHICLE]" in out
    assert "a.b@x.com" not in out and "1234" not in out


def test_pin_code_with_cue():
    out = redact("Nanded pin 431601 area").text
    assert "[PIN]" in out and "431601" not in out


def test_plain_numbers_untouched():
    assert redact("road broken for 15 days, 3 potholes").text == "road broken for 15 days, 3 potholes"


def test_person_numbering():
    out = redact("My name is Ravi Patil. My neighbour Sunita Rao also complained.").text
    assert "[PERSON_1]" in out and "[PERSON_2]" in out
    assert "Ravi" not in out and "Sunita" not in out


def test_marathi_name_heuristic():
    out = redact("माझे नाव सुनील जाधव आहे").text
    assert "[PERSON_1]" in out and "सुनील" not in out


def test_hindi_name_heuristic():
    out = redact("मेरा नाम रमेश कुमार है").text
    assert "[PERSON_1]" in out and "रमेश" not in out


def test_entities_never_hold_originals():
    r = redact("call 9876543210")
    assert all("9876543210" not in v for pair in r.entities for v in pair)


def test_contains_pii():
    assert contains_pii("call 9876543210")
    assert contains_pii("९८७६५४३२१०")
    assert not contains_pii(redact("call 9876543210 or a@b.in").text)


def test_gps_coordinates_redacted():
    out = redact("exact spot 19.153421, 77.312345 near temple").text
    assert "[LOCATION_REDACTED]" in out and "19.153421" not in out


def test_house_address_redacted():
    out = redact("I live at house no 42, lane 3 in CIDCO").text
    assert "[LOCATION_REDACTED]" in out and "42" not in out
    assert "CIDCO" in out  # broad locality is kept


def test_same_person_same_placeholder():
    out = redact("My name is Ravi Patil. Ask for Mr Ravi Patil at the gate.").text
    assert out.count("[PERSON_1]") == 2 and "[PERSON_2]" not in out


def test_redaction_over_test_set_leaves_no_detectable_pii():
    import json
    from pathlib import Path

    items = json.loads((Path(__file__).resolve().parents[3] / "data/test/multilingual_complaints.json").read_text(encoding="utf-8"))
    for item in items:
        assert not contains_pii(redact(item["text"]).text), item["id"]


@pytest.mark.parametrize("text", ["call 09876543210", "call 0 98765 43210", "call 0-9876543210"])
def test_trunk_prefixed_phone_redacted(text):
    out = redact(text).text
    assert "[PHONE]" in out and "9876" not in out
    assert contains_pii(text)


def test_lowercase_vehicle_redacted():
    out = redact("truck mh26ab1234 blocks the road, also Mh 26 Ab 1234").text
    assert out.count("[VEHICLE]") == 2 and "1234" not in out


def test_place_names_from_config_never_redacted():
    from app.privacy.redact import set_place_allowlist

    set_place_allowlist({"Ravi", "Loha", "Mukhed"})
    try:
        out = redact("Mr Ravi says the road in Ravi village of Mukhed is broken; call 9876543210").text
        assert "Ravi village" in out and "Mukhed" in out
        assert "[PHONE]" in out
        out2 = redact("My name is Loha").text  # a cue phrase cannot turn a place into a person
        assert out2 == "My name is Loha"
    finally:
        set_place_allowlist(set())


def test_second_pass_respects_word_boundaries():
    out = redact("My name is Ram. Rampur road near Ram's shop is broken").text
    assert "Rampur" in out
    assert out.startswith("My name is [PERSON_1]")


def test_redact_does_not_mutate_or_store():
    original = "call 9876543210"
    r = redact(original)
    assert original == "call 9876543210" and r.text != original
