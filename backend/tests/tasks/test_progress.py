"""What counts as progress between two hand-offs: a new finding, a new photo, the citizen's own details or a finished earlier
task. Words alone never do, however long or often they are changed."""
import numpy as np
import pytest
from sqlmodel import Session

from app.core import tasks as core
from app.core.models.evidence import encode_png
from app.db.models import Evidence, StatusEvent, TaskEvidence
from tests.auth import auth
from tests.tasks.helpers import GID, LIGHT, NEW, ROAD, SENIOR, act, burst, finish, mails, move, ok, plan, rid, rows, task

LONG = ("After careful consideration of all aspects of this matter and in view of the circumstances explained earlier, the undersigned "
        "is of the opinion that suitable necessary action may kindly be initiated at the appropriate level without any further delay")
OTHER = "Having regard to everything stated above the present office would respectfully submit that somebody else ought to look into it soon"


@pytest.fixture
def case_(live):
    c, app = live
    burst(app)
    ok(plan(c))
    return c, app


def png(seed: int) -> bytes:
    return encode_png(np.random.default_rng(seed).integers(0, 255, (72, 80), dtype=np.uint8))


def photo(c, tid, data: bytes, officer="D001-O1", version=None, request_id=None, **form):
    return c.post(f"/api/tasks/{tid}/evidence", data={"request_id": request_id or rid(), "version": version or task(c, tid)["version"], **form},
                  files={"file": ("site.png", data, "image/png")}, headers=auth(officer))


@pytest.mark.parametrize("kind", [None, "condition", "cause", "ownership"])
@pytest.mark.parametrize("words", [LONG, OTHER])
def test_a_long_note_without_a_finding_is_no_progress(case_, words, kind):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    assert ok(act(c, LIGHT, "progress", note=words, finding=kind))["outcome"] == "noted"
    r = ok(move(c, LIGHT, "D005", findings=words, finding=kind))
    assert r["outcome"] == "escalated" and task(c, LIGHT)["escalated_to"] == SENIOR


def test_a_real_finding_that_is_not_marked_as_one_is_only_a_note(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    assert ok(act(c, LIGHT, "progress", note=NEW))["outcome"] == "noted"
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "escalated"


@pytest.mark.parametrize("again", [
    "We inspected the site once more: that cable really does run below the culvert which the other department keeps",
    "CABLE!! culvert -- cable, culvert; site inspected, runs, department",
    "Officers verified yesterday afternoon together with staff that the cable and the culvert are exactly where they were"])
def test_a_finding_said_in_other_words_does_not_count_again(case_, again):
    c, _ = case_
    assert ok(move(c, LIGHT, "D008", findings=NEW, finding="cause"))["outcome"] == "moved"
    assert ok(move(c, LIGHT, "D005", findings=again, finding="location"))["outcome"] == "escalated"


def test_what_the_complaint_already_says_is_no_finding(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    r = ok(move(c, LIGHT, "D005", findings="Visited yesterday morning, the pipeline burst there and the streetlight is not working", finding="condition"))
    assert r["outcome"] == "escalated"


def test_written_findings_cannot_keep_a_task_going_round(case_):
    """Even invented findings that name something new each time: each kind counts once, and only two in a round."""
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    said = [("cause", "Digging showed that the fuse melted during heavy storms"), ("access", "The gate stays locked, keys kept elsewhere by guards"),
            ("location", "Measured again, the transformer stands beyond that boundary"), ("condition", "Old wooden bridge planks look rotten underneath")]
    out = [ok(move(c, LIGHT, to, findings=f, finding=k))["outcome"] for to, (k, f) in zip(("D005", "D008", "D005"), said)]
    assert out == ["moved", "moved", "escalated"]


def test_the_same_kind_of_finding_counts_once(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    assert ok(move(c, LIGHT, "D005", findings="Digging showed that the fuse melted during heavy storms", finding="cause"))["outcome"] == "moved"
    assert ok(move(c, LIGHT, "D008", findings="Now the transformer seems responsible instead, testing continues", finding="cause"))["outcome"] == "escalated"


def test_changing_notes_again_and_again_bypasses_nothing(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    for i in range(6):
        assert ok(act(c, LIGHT, "progress", note=f"Update {i}: {LONG[i * 9:]}", finding=("cause", "condition", "location")[i % 3]))["outcome"] == "noted"
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "escalated"


@pytest.mark.parametrize("text", ["खोदकाम केल्यावर भूमिगत केबल तुटलेली आढळली, दुरुस्ती विभागाकडे साहित्य नाही", "खुदाई करने पर भूमिगत केबल कटी मिली, मरम्मत का सामान चाहिए"])
def test_findings_are_understood_in_marathi_and_hindi(case_, text):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    assert ok(move(c, LIGHT, "D005", findings=text, finding="cause"))["outcome"] == "moved"


def test_one_finding_excuses_one_hand_off_only(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    ok(act(c, LIGHT, "progress", note=NEW, finding="cause"))
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "moved"
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "escalated"


def test_an_unknown_kind_of_finding_is_refused(case_):
    c, _ = case_
    assert act(c, LIGHT, "progress", note=NEW, finding="weather").status_code == 422
    assert move(c, LIGHT, "D008", findings=NEW, finding="weather").status_code == 422


# ---------------------------------------------------------------- photos

def test_a_new_photo_is_evidence_and_an_old_one_is_not(case_):
    c, app = case_
    ok(move(c, LIGHT, "D008"))
    owner = task(c, LIGHT)["officer_id"]
    assert ok(photo(c, LIGHT, png(1), owner, note="The pole from the road side"))["outcome"] == "progress"
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "moved"
    assert ok(photo(c, LIGHT, png(1)))["outcome"] == "noted"  # the same photo again
    brighter = encode_png(np.clip(np.random.default_rng(1).integers(0, 255, (72, 80), dtype=np.uint8).astype(int) + 3, 0, 255))
    assert ok(photo(c, LIGHT, brighter))["outcome"] == "noted"  # and hardly changed
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "escalated"
    assert len(rows(app, TaskEvidence)) == 3  # everything sent is kept


def test_a_photo_of_another_case_or_of_nothing_is_no_evidence(case_):
    c, app = case_
    from app.core.models.evidence import image_dhash, sha256_bytes
    with Session(app.state.engine) as s:
        s.add(Evidence(grievance_id="NND-2026-000001", officer_id="D001-O2", sha256=sha256_bytes(png(5)), phash=image_dhash(png(5))))
        s.commit()
    assert ok(photo(c, LIGHT, png(5)))["outcome"] == "noted"
    assert ok(photo(c, LIGHT, encode_png(np.full((40, 40), 90, dtype=np.uint8))))["outcome"] == "noted"
    assert photo(c, LIGHT, b"this is no picture").status_code == 422
    assert photo(c, LIGHT, b"\x89PNG\r\n\x1a\n" + b"x" * (10 * 1024 * 1024 + 1)).status_code == 413


def test_the_citizens_own_photo_is_no_new_evidence(case_):
    c, app = case_
    from app.core.citizen_photos import _path
    from app.db.models import CitizenPhoto
    with Session(app.state.engine) as s:
        s.add(CitizenPhoto(id="a" * 32, session_id="s", grievance_id=GID))
        s.commit()
    path = _path(app.state.settings, "a" * 32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png(7))
    try:
        assert ok(photo(c, LIGHT, png(7)))["outcome"] == "noted"
    finally:
        path.unlink()


def test_who_may_send_and_see_a_photo(live):
    c, app = live
    burst(app, sensitive=True, identity_hiding=True)
    ok(plan(c))
    owner = task(c, LIGHT)["officer_id"]
    assert photo(c, LIGHT, png(2), "D003-O2", version=1).status_code == 403
    ok(photo(c, LIGHT, png(2), owner))
    h = next(h for h in task(c, LIGHT)["history"] if h["photo"])
    url = f"/api/tasks/{LIGHT}/evidence/{h['photo']}"
    assert c.get(url, headers=auth(owner)).content == png(2)
    assert c.get(url, headers=auth("D003-O2")).status_code == 404
    assert c.get(url, headers={"Authorization": ""}).status_code == 401
    assert c.get(url.replace(LIGHT, ROAD)).status_code == 404


def test_a_photo_sent_twice_with_one_request_is_kept_once(case_):
    c, app = case_
    v = task(c, LIGHT)["version"]
    a, b = (photo(c, LIGHT, png(3), version=v, request_id="photo-once") for _ in range(2))
    assert ok(a)["outcome"] == ok(b)["outcome"] == "progress" and b.json()["repeated"] and len(rows(app, TaskEvidence)) == 1
    finish(c, LIGHT)
    assert photo(c, LIGHT, png(4)).status_code == 409


# ---------------------------------------------------------------- the citizen, earlier tasks

def test_details_from_the_citizen_count_once(case_):
    c, app = case_
    ok(move(c, LIGHT, "D008"))
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=GID, from_status="ASSIGNED", to_status="ASSIGNED", actor="CITIZEN", note="added: Nearest landmark"))
        s.commit()
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "moved"
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "escalated"


def test_details_from_the_citizen_count_while_the_demo_clock_runs_ahead(case_):
    c, app = case_
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    app.state.clock = SimpleNamespace(now=lambda: datetime.now(timezone.utc) + timedelta(days=3))
    ok(move(c, LIGHT, "D008"))
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=GID, from_status="ASSIGNED", to_status="ASSIGNED", actor="CITIZEN", note="added: Nearest landmark"))
        s.commit()
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "moved"


def test_a_citizen_who_only_asks_again_brings_nothing_new(case_):
    c, app = case_
    ok(move(c, LIGHT, "D008"))
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=GID, from_status="ASSIGNED", to_status="ASSIGNED", actor="CITIZEN", note="asked again"))
        s.commit()
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "escalated"


def test_a_finished_prerequisite_excuses_one_hand_off(case_):
    c, app = case_
    ok(move(c, ROAD, "D008"))
    finish(c, f"{GID}-T1")
    assert ok(move(c, ROAD, "D001"))["outcome"] == "moved"
    assert ok(move(c, ROAD, "D008"))["outcome"] == "escalated"
    assert len(mails(app, "task_loop")) == 1


def test_both_shipped_configurations_name_kinds_and_things(live):
    from app.domain.loader import load_domain
    from tests.rules.helpers import ROOT
    for d in ("district", "college"):
        cfg = load_domain(d, ROOT).tasks
        assert len(cfg.finding_kinds) >= 4 and len(cfg.finding_words) >= 15 and cfg.written_findings == 2
    assert core.words("रस्ता, दुरुस्त!") == ["रस्ता", "दुरुस्त"]  # vowel signs belong to the word
