"""The comparisons themselves, on made-up photos."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.domain.models import VerificationConfig
from app.evidence.checks import Photo, Spot, blocking, examine
from app.evidence.metadata import media_type, read_details
from tests.verification.pictures import jpeg, resized, road

NOW = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
SINCE = NOW - timedelta(days=4)
HERE, FAR = (19.15, 77.32), (19.75, 77.32)
CFG = VerificationConfig(editors=("photoshop", "snapseed"))


def look(after, before=(), earlier=(), **more):
    make = lambda xs, start: [Photo(d, start + i, read_details(d)) for i, d in enumerate(xs)]  # noqa: E731
    return examine(make(after, 1), make(before, 50), make(earlier, 80), **{**dict(cfg=CFG, spot=Spot(*HERE, 2.0), since=SINCE, now=NOW, reported_at=None, reused=[], still_shows=None,
                                                                         evidence_mode=None, hide_positions=False), **more})


def codes(r):
    return {f["code"] for f in r["findings"]}


def good(seed=1, **kw):
    return jpeg(road(seed), **{**dict(spot=HERE, taken=NOW - timedelta(hours=1), offset="+00:00"), **kw})


def test_an_honest_pair_passes_and_nothing_claims_that_it_is_repaired():
    r = look([good()], [jpeg(road(hole=True))])
    assert r["result"] == "PASS" and r["next_action"] == "ask_citizen" and r["findings"] == [] and r["label"] == "recommendation"
    assert r["comparison"] == {"result": "PASS", "same_image": False, "cropped": False, "same_view": "likely", "issue_changed": "not_checked", "clear_enough": True}
    assert r["location"] == r["time"] == "CONSISTENT"


@pytest.mark.parametrize("copy", [lambda a: jpeg(a, quality=95), lambda a: jpeg(a, quality=35), lambda a: jpeg(resized(a, 0.6)), lambda a: jpeg(np.clip(a * 0.8 + 30, 0, 255).astype(np.uint8))],
                         ids=["the same", "compressed", "made smaller", "brighter"])
def test_one_picture_for_before_and_after(copy):
    r = look([copy(road(3, hole=True))], [jpeg(road(3, hole=True))])
    assert r["result"] == "FLAGGED" and "same_before_after" in codes(r) and r["comparison"]["same_image"] and r["comparison"]["result"] == "FLAGGED"


@pytest.mark.parametrize("seed", range(4, 10))
@pytest.mark.parametrize("cut", [(30, 340, 40, 440), (60, 300, 100, 400), (0, 200, 0, 250)])
def test_a_cut_out_of_the_first_photo_is_found(seed, cut):
    a = road(seed, hole=True)
    r = look([jpeg(resized(a[cut[0]:cut[1], cut[2]:cut[3]], 1.4))], [jpeg(a)])
    assert "cropped_photo" in codes(r) or "same_before_after" in codes(r), r["comparison"]
    assert r["result"] == "FLAGGED"


def test_photos_of_other_places_are_not_called_copies():
    wrong = [(a, b) for a in range(20, 32) for b in range(40, 44) if codes(look([jpeg(road(a))], [jpeg(road(b, hole=True))])) & {"same_before_after", "cropped_photo"}]
    assert wrong == []
    assert look([good(21)], [jpeg(road(41))])["comparison"]["same_view"] == "cannot_tell"


def test_a_real_repair_seen_from_the_same_place_is_not_called_a_copy():
    assert [s for s in range(20, 40) if look([jpeg(road(s))], [jpeg(road(s, hole=True))])["duplicates"]] == []


def test_the_photo_of_an_earlier_report_again():
    r = look([jpeg(road(5), quality=60)], [], [jpeg(road(5))])
    assert "repeated_photo" in codes(r) and r["result"] == "FLAGGED"


def test_place_and_time_written_in_the_photo():
    far, old = look([good(spot=FAR)]), look([good(taken=SINCE - timedelta(days=30))])
    assert far["result"] == "FLAGGED" and far["location"] == "INCONSISTENT" and far["files"][0]["km"] == pytest.approx(66.7, abs=0.5)
    assert old["result"] == "FLAGGED" and old["time"] == "INCONSISTENT"
    assert look([good(taken=NOW + timedelta(hours=3))])["time"] == "INCONSISTENT"
    assert look([good(taken=NOW + timedelta(minutes=5))])["time"] == "CONSISTENT"  # clocks differ a little
    assert look([good(spot=FAR)], hide_positions=True)["files"][0]["km"] is None


def test_missing_details_are_only_mentioned():
    r = look([jpeg(road(6))])
    assert r["result"] == "PASS" and {"no_location", "no_capture_time", "nothing_to_compare"} == set(r["missing"]) and blocking(r) == []
    assert (r["location"], r["time"]) == ("MISSING", "MISSING")


def test_the_photo_and_the_device_name_different_places():
    d = good(spot=FAR)
    r = examine([Photo(d, 1, read_details(d), reported=HERE)], [], [], cfg=CFG, spot=None, since=SINCE, now=NOW, reported_at=None, reused=[], still_shows=None, evidence_mode=None, hide_positions=False)
    assert r["result"] == "MANUAL_REVIEW_REQUIRED" and "locations_disagree" in codes(r) and r["location"] == "NOT_COMPARABLE"


def test_a_program_that_edits_pictures_is_for_a_person_to_judge():
    r = look([good(software="Adobe Photoshop 25.0")])
    assert r["result"] == "MANUAL_REVIEW_REQUIRED" and "edited_in_program" in codes(r)
    assert "strongly_compressed" in codes(r := look([good(quality=12)])) and r["result"] == "PASS"


def test_photos_that_show_nothing_are_not_enough():
    for bad in (np.full((360, 480), 120, dtype=np.uint8), resized(road(7), 0.3), np.tile(np.linspace(20, 200, 480), (360, 1)).astype(np.uint8)):
        r = look([jpeg(bad)])
        assert r["result"] == "INSUFFICIENT_EVIDENCE" and r["next_action"] == "more_evidence_or_inspection" and not r["comparison"]["clear_enough"]
    assert look([jpeg(np.full((360, 480), 120, dtype=np.uint8)), good()])["result"] == "PASS"  # another one is clear
    assert look([])["result"] == "INSUFFICIENT_EVIDENCE" and look([], evidence_mode="officer_note")["result"] == "PASS"
    assert look([good()], evidence_mode="before_after")["result"] == "INSUFFICIENT_EVIDENCE"


def test_the_configuration_decides_what_a_finding_leads_to():
    cfg = VerificationConfig(findings={"no_location": "MANUAL_REVIEW_REQUIRED"})
    assert look([jpeg(road(6))], cfg=cfg)["result"] == "MANUAL_REVIEW_REQUIRED"
    with pytest.raises(ValueError):
        VerificationConfig(findings={"no_location": "FRAUD"})
    with pytest.raises(ValueError):
        VerificationConfig(reminder_hours=(48, 24))


def test_the_type_of_a_file_comes_from_its_contents():
    assert media_type(jpeg(road())) == "image/jpeg" and media_type(b"%PDF-1.7 x") == "application/pdf"
    assert media_type(b"MZ\x90 program") is None and media_type(b"<html>") is None and media_type(b"") is None
    assert read_details(b"\xff\xd8\xff broken") is None and read_details(jpeg(road())[:3000]) is None


def test_details_of_a_photo():
    d = read_details(jpeg(road(), spot=(-19.5, 77.25), taken=datetime(2026, 1, 5, 10, 0), device="Demo Phone<script>", software="X"))
    assert d.lat == pytest.approx(-19.5, abs=1e-4) and d.lon == pytest.approx(77.25, abs=1e-4) and (d.width, d.height) == (480, 360)
    assert d.taken_at == datetime(2026, 1, 5, 4, 30, tzinfo=timezone.utc)  # local time of the district when the photo names none
    assert "<" not in d.device
