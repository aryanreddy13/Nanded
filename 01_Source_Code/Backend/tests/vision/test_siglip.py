"""Photo loading and face blur around the backbone, which is replaced by a fixed embedding."""
import io

import numpy as np
import pytest

from app.config import REPO_ROOT
from app.vision.base import PhotoError, VisionError
from app.vision.siglip import SiglipVision

cv2 = pytest.importorskip("cv2", reason="requirements-vision.txt not installed")
Image = pytest.importorskip("PIL.Image")


@pytest.fixture
def vision(monkeypatch):
    v = SiglipVision(REPO_ROOT / "models" / "vision")
    monkeypatch.setattr(v, "_load", lambda: None)
    seen = []
    monkeypatch.setattr(v, "_embed", lambda rgb: (seen.append(rgb), v.head.arrays["text_mat"][v.head.classes.index("pothole")])[1])
    v.seen = seen
    return v


def jpeg(size=(900, 600), exif=None):
    im = Image.fromarray(np.random.default_rng(0).integers(0, 255, (size[1], size[0], 3), dtype=np.uint8))
    out = io.BytesIO()
    im.save(out, format="JPEG", **({"exif": exif} if exif else {}))
    return out.getvalue()


def test_reads_a_photo_scaled_down(vision):
    r = vision.read(jpeg(), "district")
    assert r.labels[0].name == "pothole" and max(vision.seen[0].shape[:2]) == 640


def test_only_the_hour_is_taken_from_exif(vision):
    exif = Image.Exif()
    exif[306] = "2026:12:01 22:15:00"
    assert vision._open(jpeg(exif=exif))[1] == 22 and vision._open(jpeg())[1] is None


def test_a_file_that_is_not_a_photo_is_refused(vision):
    with pytest.raises(PhotoError):
        vision.read(b"not a photo", "district")


def test_the_model_sees_blurred_faces(vision, monkeypatch):
    class Detector:
        def detect(self, img):
            return 1, np.array([[200, 150, 120, 120] + [0] * 11], dtype=np.float32)

    monkeypatch.setattr(cv2.FaceDetectorYN, "create", lambda *a, **k: Detector())
    data = jpeg((640, 480))
    before = vision._open(data)[0]
    vision.read(data, "district")
    after = vision.seen[0]
    detail = [np.abs(np.diff(x[160:260, 210:310].astype(int), axis=1)).mean() for x in (before, after)]
    assert detail[0] > 10 and detail[1] < 2  # neighbouring pixels no longer differ: no features left
    assert abs(after[400:, :100].astype(int) - before[400:, :100]).max() == 0


def test_a_broken_face_detector_stops_the_reading(vision, monkeypatch):
    def boom(*a, **k):
        raise cv2.error("no model")

    monkeypatch.setattr(cv2.FaceDetectorYN, "create", boom)
    with pytest.raises(VisionError):
        vision.read(jpeg(), "district")
    assert vision.seen == []
