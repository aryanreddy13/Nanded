"""Photo classes -> Category Master, from config only (RULE-2)."""
import pytest

from app.config import REPO_ROOT
from app.domain.loader import load_domain
from app.vision.base import PhotoLabel, PhotoReading
from app.vision.categories import PhotoCategories, load_photo_categories, suggest
from app.vision.head import PhotoHead

DISTRICT = load_domain("district", REPO_ROOT)


def reading(*pairs):
    return PhotoReading(clear_issue=True, labels=tuple(PhotoLabel(n, n, c) for n, c in pairs))


@pytest.mark.parametrize("name", ["district", "college"])
def test_shipped_maps_use_known_classes(name):
    domain = load_domain(name, REPO_ROOT)
    head = PhotoHead(REPO_ROOT / "models" / "vision")
    m = load_photo_categories(domain, REPO_ROOT)
    assert m.classes and set(m.classes) <= set(head.domain_classes(name))


def test_an_electrical_hazard_is_not_hidden_from_the_citizen():
    out = suggest(reading(("exposed_wiring", 0.9)), load_photo_categories(DISTRICT, REPO_ROOT))
    assert [DISTRICT.categories[c].subcategory for c, _ in out] == ["Exposed wire / electrical hazard"]


def test_an_unknown_category_is_refused(tmp_path):
    folder = tmp_path / "config" / "district"
    folder.mkdir(parents=True)
    (folder / "photo_categories.yaml").write_text("show_above: 0.1\nclasses:\n  pothole: [C999]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="C999"):
        load_photo_categories(DISTRICT, tmp_path)


def test_suggest_merges_classes_of_one_category_and_drops_weak_and_unmapped():
    m = PhotoCategories(show_above=0.1, classes={"pothole": ("C001",), "road_crack": ("C001",), "blocked_drain": ("C008",)})
    out = suggest(reading(("pothole", 0.5), ("illegal_parking", 0.3), ("road_crack", 0.15)), m)
    assert out == [("C001", 0.5)]
    assert suggest(reading(("blocked_drain", 0.05)), m) == []
