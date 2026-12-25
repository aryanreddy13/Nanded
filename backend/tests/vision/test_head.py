"""The teammate's classifier head, run on made-up embeddings (no torch, no backbone, no photos)."""
import numpy as np
import pytest

from app.config import REPO_ROOT
from app.vision.head import PhotoHead

HEAD = PhotoHead(REPO_ROOT / "models" / "vision")


def emb(name):
    return HEAD.arrays["text_mat"][HEAD.classes.index(name)]


def test_a_class_prototype_is_read_as_that_class():
    r = HEAD.read(emb("pothole"), "district", brightness=100)
    assert r.clear_issue and r.labels[0].name == "pothole" and r.labels[0].description == "Pothole on road"
    assert len(r.labels) == 3 and r.labels[0].confidence >= r.labels[1].confidence >= r.labels[2].confidence


def test_classes_of_the_other_domain_are_never_returned():
    r = HEAD.read(emb("pothole"), "college", brightness=100)
    assert "pothole" not in [x.name for x in r.labels]


def test_an_ordinary_scene_has_no_clear_issue():
    r = HEAD.read(HEAD.arrays["ood_neg_mat"][0], "district", brightness=100)
    assert not r.clear_issue and r.labels == ()


def test_daylight_lowers_streetlight_off_and_photo_time_beats_brightness():
    def conf(**kw):
        r = HEAD.read(emb("light_off_night"), "district", **kw)
        return next((x.confidence for x in r.labels if x.name == "light_off_night"), 0.0)

    assert conf(brightness=30) > conf(brightness=200)
    assert conf(brightness=200, hour=22) == conf(brightness=30)


def test_unknown_domain_is_refused():
    with pytest.raises(ValueError):
        HEAD.read(np.ones(768, dtype=np.float32), "hospital", brightness=100)
