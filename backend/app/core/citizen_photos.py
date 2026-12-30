"""Photos a citizen sends with a complaint, kept on this machine for the officer handling it.

Each photo is written again from its pixels, so the GPS position and other details a phone hides in the file are
gone (RULE-6). A photo whose complaint was never sent goes after a day.
"""
import io
import logging
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlmodel import Session, select

from app.config import Settings
from app.core.models.evidence import image_dhash
from app.db.models import CitizenPhoto, Grievance, utcnow

log = logging.getLogger("nyaya.photos")

MAX_SIDE = 1600
MAX_PIXELS = 60_000_000
MAX_PER_CASE = 5
KEEP_UNSENT = timedelta(days=1)


def _path(settings: Settings, photo_id: str) -> Path:
    return path_of(settings.evidence_dir or settings.repo_root / "data" / "evidence", photo_id)


def path_of(root: Path, photo_id: str) -> Path:
    return root / "citizen" / f"{photo_id}.jpg"


def without_details(data: bytes) -> bytes | None:
    """The picture alone, upright and at most MAX_SIDE wide or tall. None when it cannot be read."""
    try:
        from PIL import Image, ImageOps
    except ImportError:  # optional library; without it the hidden details cannot be removed, so nothing is kept
        log.warning("photo not kept: pillow is not installed")
        return None
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > MAX_PIXELS:
                return None
            img.draft("RGB", (MAX_SIDE, MAX_SIDE))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            plain = Image.new("RGB", img.size)
            plain.paste(img)
            out = io.BytesIO()
            plain.save(out, "JPEG", quality=85)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _drop(session: Session, settings: Settings, rows: list[CitizenPhoto]) -> None:
    for row in rows:
        _path(settings, row.id).unlink(missing_ok=True)
        session.delete(row)


def _unsent(session: Session, session_id: str) -> list[CitizenPhoto]:
    return list(session.exec(select(CitizenPhoto).where(
        CitizenPhoto.session_id == session_id, CitizenPhoto.grievance_id == None).order_by(CitizenPhoto.created_at)))  # noqa: E711


def wipe_location(row: CitizenPhoto) -> None:
    row.lat = None
    row.lon = None
    row.accuracy_m = None
    row.captured_at = None


def keep(session: Session, settings: Settings, session_id: str, data: bytes, *,
         lat: float | None = None, lon: float | None = None, accuracy_m: float | None = None,
         captured_at: datetime | None = None, shield: bool = False) -> bool:
    """Hold a photo until its complaint is sent. The newest MAX_PER_CASE are kept.
    Capture GPS/time are held only temporarily during intake (never if shield=True) and deleted at submit if sensitive,
    identity-hiding, or uncategorised (RULE-6)."""
    _drop(session, settings, list(session.exec(select(CitizenPhoto).where(
        CitizenPhoto.grievance_id == None, CitizenPhoto.created_at < utcnow() - KEEP_UNSENT))))  # noqa: E711
    clean = without_details(data)
    if clean is not None:
        _drop(session, settings, _unsent(session, session_id)[:-(MAX_PER_CASE - 1)])
        has_gps = not shield and lat is not None and lon is not None
        row = CitizenPhoto(
            id=uuid.uuid4().hex,
            session_id=session_id,
            lat=lat if has_gps else None,
            lon=lon if has_gps else None,
            accuracy_m=accuracy_m if has_gps else None,
            captured_at=captured_at if not shield else None,
            phash=image_dhash(clean),
        )
        path = _path(settings, row.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(clean)
        session.add(row)
    session.commit()
    return clean is not None


def attach(session: Session, session_id: str, g: Grievance) -> list[str]:
    """Hand this chat's photos to its case. Delete any held GPS/time if sensitive, identity-hiding, or uncategorised."""
    forbid_meta = g.sensitive or g.identity_hiding or g.category_id is None
    rows = _unsent(session, session_id)
    for row in rows:
        row.grievance_id = g.id
        if forbid_meta:
            wipe_location(row)
        session.add(row)
    return [row.id for row in rows]


def wipe_case_locations(session: Session, gid: str) -> None:
    """Remove stored capture location/time when a case is or becomes sensitive/identity-hiding (RULE-6)."""
    for row in of_case(session, gid):
        wipe_location(row)
        session.add(row)


def of_case(session: Session, gid: str) -> list[CitizenPhoto]:
    return list(session.exec(select(CitizenPhoto).where(CitizenPhoto.grievance_id == gid).order_by(CitizenPhoto.created_at)))


def file_of(session: Session, settings: Settings, gid: str, photo_id: str) -> Path | None:
    row = session.get(CitizenPhoto, photo_id)
    if row is None or row.grievance_id != gid:
        return None
    path = _path(settings, row.id)
    return path if path.exists() else None
