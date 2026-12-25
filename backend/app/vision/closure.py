"""Does an officer's "after" photo still show the reported problem? A recommendation (RULE-7) that can only send a
closure to a human, never approve one."""
from pathlib import Path

from pydantic import BaseModel

from app.domain.models import DomainConfig
from app.vision.base import PhotoError, VisionError, VisionProvider
from app.vision.categories import load_photo_categories


class PhotoCheck(BaseModel):
    checked: int = 0
    failed: int = 0
    still_shows: str | None = None  # description of the problem still visible
    confidence: float | None = None
    label: str = "recommendation"


def check_photos(vision: VisionProvider, photos: list[bytes], category_id: str, domain: DomainConfig,
                 root: Path) -> PhotoCheck:
    out, same = PhotoCheck(), load_photo_categories(domain, root).classes
    for data in photos:
        try:
            reading = vision.read(data, domain.name)
        except (PhotoError, VisionError):
            out.failed += 1
            continue
        out.checked += 1
        top = reading.labels[0] if reading.clear_issue and reading.labels else None
        if (top and top.confidence >= domain.min_confidence and category_id in same.get(top.name, ())
                and top.confidence > (out.confidence or 0)):
            out.still_shows, out.confidence = top.description, top.confidence
    return out
