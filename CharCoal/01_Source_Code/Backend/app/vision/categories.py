"""Photo classes -> Category Master entries, from config/<domain>/photo_categories.yaml."""
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.domain.models import DomainConfig
from app.vision.base import PhotoReading


@dataclass(frozen=True)
class PhotoCategories:
    show_above: float
    classes: dict[str, tuple[str, ...]]


def load_photo_categories(domain: DomainConfig, root: Path) -> PhotoCategories:
    path = root / "config" / domain.name / "photo_categories.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, ids in cfg["classes"].items():
        for cid in ids:
            if cid not in domain.categories:
                raise ValueError(f"{path}: {name} maps to {cid}, which is not in the Category Master")
    return PhotoCategories(cfg["show_above"], {k: tuple(v) for k, v in cfg["classes"].items()})


def suggest(reading: PhotoReading, m: PhotoCategories) -> list[tuple[str, float]]:
    """(category_id, confidence), best first; a category keeps the confidence of its strongest class."""
    out: dict[str, float] = {}
    for label in reading.labels:
        if label.confidence >= m.show_above:
            for cid in m.classes.get(label.name, ()):
                out.setdefault(cid, label.confidence)
    return list(out.items())
