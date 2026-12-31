"""Citizen photo -> category suggestion, kept for the officer. The citizen decides; on a confidential case only its officer and supervisors see it."""
import io
import json
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Draft, Evidence, LedgerEntry
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.vision.base import PhotoError, VisionError
from tests.auth import ANON, auth, staff_client
from tests.vision.fakes import FakeVision


@pytest.fixture
def make(tmp_path):
    clients = []

    def _make(vision, category="C001"):
        llm = FakeLLM({IntakeDraftLLM: lambda s, u: IntakeDraftLLM(
            category_id=category, description="x", taluka="Loha", language="en", confidence=0.9)})
        app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}", hmac_secret="t", llm_provider="fake",
                                  evidence_dir=tmp_path / "ev"), seed=True, llm=llm)
        c = staff_client(app)
        c.__enter__()
        clients.append(c)
        app.state.vision = vision
        return c, app

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def photo(c, data=b"img", **form):
    return c.post("/api/intake/photo", data={"session_id": "s1", "language": "en", **form},
                  files={"photo": ("p.jpg", data, "image/jpeg")})


def draft(c, text="Something is wrong near Loha bus stand"):
    return c.post("/api/intake/draft", json={"session_id": "s1", "text": text}).json()["draft_id"]


def records(app):
    with Session(app.state.engine) as s:
        return [json.loads(e.record_json) for e in s.exec(select(LedgerEntry))]


def test_confident_photo_suggests_a_category_and_is_logged(make, tmp_path):
    c, app = make(FakeVision(("pothole", 0.91), ("blocked_drain", 0.2)))
    r = photo(c)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "suggested" and b["label_kind"] == "recommendation" and b["message"]
    assert [x["category_id"] for x in b["suggestions"]] == ["C001", "C008"] and b["suggestions"][0]["label"]
    rec = next(x for x in records(app) if x["tool"] == "photo_category")
    assert rec["actor"] == "AI_SYSTEM" and rec["model"] == "fake-vision" and rec["confidence"] == 0.91
    with Session(app.state.engine) as s:
        assert not s.exec(select(Evidence)).all() and not s.exec(select(Draft)).all()
    assert not (tmp_path / "ev").exists()


def test_low_confidence_and_unmapped_and_no_issue_leave_it_to_the_citizen(make):
    c, app = make(FakeVision(("pothole", 0.4)))
    assert photo(c).json()["status"] == "unsure"
    app.state.vision = FakeVision(("illegal_parking", 0.95))
    b = photo(c).json()
    assert b["status"] == "no_match" and b["suggestions"] == []
    app.state.vision = FakeVision(clear=False)
    assert photo(c).json()["status"] == "no_match"


def test_photo_that_agrees_with_the_draft_says_so_and_never_changes_the_draft(make):
    c, app = make(FakeVision(("pothole", 0.9)))
    d = draft(c)
    assert photo(c, draft_id=d).json()["status"] == "matches"
    app.state.vision = FakeVision(("blocked_drain", 0.9))
    assert photo(c, draft_id=d).json()["status"] == "suggested"
    with Session(app.state.engine) as s:
        assert json.loads(s.get(Draft, d).payload_json)["category_suggestion"]["category_id"] == "C001"


def test_shield_draft_is_never_analysed(make):
    c, app = make(FakeVision(("pothole", 0.9)))
    sens = next(x.category_id for x in app.state.domain.categories.values() if x.sensitive)
    c2, app2 = make(FakeVision(("pothole", 0.9)), category=sens)
    b = photo(c2, draft_id=draft(c2)).json()
    assert b["status"] == "skipped" and b["suggestions"] == [] and app2.state.vision.calls == 0


def test_off_or_failing_model_is_unavailable_not_an_error(make):
    c, app = make(None)
    r1 = photo(c)
    assert r1.json()["status"] == "unavailable" and c.get("/health").json()["photo_check"] is False
    assert "not available" not in r1.json()["message"].lower()
    assert "describe" in r1.json()["message"].lower()
    app.state.vision = FakeVision(error=VisionError("no weights"))
    r2 = photo(c)
    assert r2.json()["status"] == "unavailable" and c.get("/health").json()["photo_check"] is True
    assert "not available" not in r2.json()["message"].lower()


def test_detected_photo_shows_detected_category_and_still_asks_to_describe(make):
    c, _ = make(FakeVision(("pothole", 0.91)))
    r = photo(c)
    b = r.json()
    assert b["status"] == "suggested"
    assert "detected" in b["message"].lower() and "describe" in b["message"].lower()
    assert b["suggestions"][0]["category_id"] == "C001"


def test_bad_uploads(make):
    c, app = make(FakeVision(error=PhotoError("unreadable")))
    assert photo(c).status_code == 422
    assert photo(c, data=b"0" * (10 * 1024 * 1024 + 1)).status_code == 413
    assert photo(c, draft_id="nope").status_code == 404


def real_jpeg() -> bytes:
    """A photo that carries GPS coordinates, as phones write them."""
    Image = pytest.importorskip("PIL.Image")
    exif = Image.Exif()
    exif.get_ifd(0x8825).update({1: "N", 2: (19.0, 9.0, 0.0), 3: "E", 4: (77.0, 18.0, 0.0)})
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), (200, 120, 40)).save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def submit(c, d):
    r = c.post("/api/grievances", json={"draft_id": d, "confirm": True})
    assert r.status_code == 201, r.text
    return r.json()["grievance_id"]


def test_the_officer_sees_the_photo_without_its_gps_and_a_citizen_cannot(make):
    from PIL import Image

    c, _ = make(FakeVision(("pothole", 0.9)))
    assert photo(c, real_jpeg()).json()["status"] == "suggested"  # before there is a draft
    gid = submit(c, draft(c))
    [p] = c.get(f"/api/grievances/{gid}/photos").json()
    r = c.get(f"/api/grievances/{gid}/photos/{p['id']}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "no-store" in r.headers["cache-control"]
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) <= 1600 and not dict(img.getexif()) and not img.getexif().get_ifd(0x8825)
    assert c.get(f"/api/grievances/{gid}/photos", headers=ANON).status_code == 401
    assert c.get(f"/api/grievances/{gid}/photos/{p['id']}", headers=ANON).status_code == 401
    other = submit(c, c.post("/api/intake/draft", json={"session_id": "s2", "text": "Another road in Loha"}).json()["draft_id"])
    assert c.get(f"/api/grievances/{other}/photos").json() == []
    assert c.get(f"/api/grievances/{other}/photos/{p['id']}").status_code == 404


def test_a_photo_is_kept_when_the_model_is_not_working(make):
    c, app = make(FakeVision(error=VisionError("no weights")))
    assert photo(c, real_jpeg()).json()["status"] == "unavailable"
    r = c.get(f"/api/grievances/{submit(c, draft(c))}/photos")
    assert r.status_code == 200 and len(r.json()) == 1


def test_a_confidential_photo_is_for_the_supervisor_and_the_assigned_officer(make):
    _, app = make(None)
    sens = next(x.category_id for x in app.state.domain.categories.values() if x.sensitive)
    c, _ = make(FakeVision(("pothole", 0.9)), category=sens)
    photo(c, real_jpeg())  # sent before anyone knew what the complaint was about
    d = draft(c)
    assert photo(c, real_jpeg(), draft_id=d).json()["status"] == "skipped"  # kept, but not read by the model
    gid = submit(c, d)
    found = c.get(f"/api/grievances/{gid}/photos").json()
    assert len(found) == 2 and c.get(f"/api/grievances/{gid}/photos/{found[0]['id']}").status_code == 200
    other = auth("D001")
    assert c.get(f"/api/grievances/{gid}/photos", headers=other).status_code == 403
    assert c.get(f"/api/grievances/{gid}/photos/{found[0]['id']}", headers=other).status_code in (403, 404)


def test_photos_of_a_complaint_that_was_never_sent_are_removed_after_a_day(make, tmp_path):
    from app.db.models import CitizenPhoto

    c, app = make(FakeVision(("pothole", 0.9)))
    photo(c, real_jpeg())
    [old] = (tmp_path / "ev").rglob("*.jpg")
    with Session(app.state.engine) as s:
        row = s.exec(select(CitizenPhoto)).one()
        row.created_at -= timedelta(days=2)
        s.add(row)
        s.commit()
    photo(c, real_jpeg(), session_id="s9")
    assert not old.exists() and len(list((tmp_path / "ev").rglob("*.jpg"))) == 1


def test_photo_gps_and_time_saved_for_officer_only_on_non_sensitive_categorised_case(make):
    from app.db.models import CitizenPhoto

    c, app = make(FakeVision(("pothole", 0.9)))
    r = photo(c, real_jpeg(), lat="18.9612", lon="77.1314", accuracy_m="14.5", captured_at="2026-12-26T10:15:00Z")
    assert r.status_code == 200
    gid = submit(c, draft(c))
    [p] = c.get(f"/api/grievances/{gid}/photos").json()
    assert abs(p["lat"] - 18.9612) < 1e-4 and abs(p["lon"] - 77.1314) < 1e-4
    assert p["accuracy_m"] == 14.5 and p["captured_at"].startswith("2026-12-26T10:15:00")
    pub = c.get(f"/api/grievances/{gid}", headers=ANON).json()
    assert "18.9612" not in json.dumps(pub)
    with Session(app.state.engine) as s:
        row = s.exec(select(CitizenPhoto)).one()
        assert row.lat is not None and row.captured_at is not None


def test_photo_gps_deleted_when_case_is_sensitive_identity_hiding_or_uncategorised(make):
    from pathlib import Path
    import tempfile
    from app.config import Settings
    from app.db.models import CitizenPhoto
    from app.llm.base import LLMError
    from app.main import create_app

    # Uncategorised draft (LLM fails -> RULE-12 fallback allows submit with category_id=None)
    def _fail(_s, _u):
        raise LLMError("down")

    llm_uncat = FakeLLM({IntakeDraftLLM: _fail})
    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'u.db'}", hmac_secret="t", llm_provider="fake",
                                  evidence_dir=tmp_path / "ev"), seed=True, llm=llm_uncat)
        with staff_client(app) as c:
            r = photo(c, real_jpeg(), lat="18.9612", lon="77.1314", accuracy_m="10.0", captured_at="2026-12-26T10:15:00Z")
            assert r.status_code == 200
            with Session(app.state.engine) as s:
                assert s.exec(select(CitizenPhoto)).one().lat == pytest.approx(18.9612)
            d = draft(c, text="Something urgent happened near Loha bus stand today")
            gid = submit(c, d)
            got = c.get(f"/api/grievances/{gid}/photos").json()
            assert len(got) == 1 and "lat" not in got[0] and "captured_at" not in got[0]
            with Session(app.state.engine) as s:
                row = s.exec(select(CitizenPhoto)).one()
                assert row.lat is None and row.lon is None and row.accuracy_m is None and row.captured_at is None

    # Sensitive case: held temporarily before draft, wiped when sensitive draft submits
    _, base_app = make(None)
    sens = next(x.category_id for x in base_app.state.domain.categories.values() if x.sensitive)
    c2, app2 = make(FakeVision(("pothole", 0.9)), category=sens)
    photo(c2, real_jpeg(), lat="18.9612", lon="77.1314", accuracy_m="10.0", captured_at="2026-12-26T10:15:00Z")
    gid2 = submit(c2, draft(c2))
    items = c2.get(f"/api/grievances/{gid2}/photos").json()
    assert len(items) == 1 and "lat" not in items[0] and "captured_at" not in items[0]
    with Session(app2.state.engine) as s:
        row = s.exec(select(CitizenPhoto)).one()
        assert row.lat is None and row.lon is None and row.captured_at is None
