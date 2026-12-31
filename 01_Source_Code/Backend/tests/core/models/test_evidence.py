"""Task 3.3: evidence hashing. SHA-256 for exact reuse, dHash (numpy, stdlib PNG/PPM decoding; Pillow optional)
for near reuse across cases."""
import numpy as np
import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.core.models.evidence import decode_image, encode_png, find_reuse, image_dhash, sha256_bytes
from app.db.models import Evidence


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def scene(seed: int, h: int = 48, w: int = 64) -> np.ndarray:
    """A synthetic 'photo': smooth gradients plus a few blocks, different per seed."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    img = (x * rng.uniform(1, 3) + y * rng.uniform(-2, 2)) % 256
    for _ in range(4):
        r, c = rng.integers(0, h - 12), rng.integers(0, w - 12)
        img[r:r + 12, c:c + 12] = rng.integers(0, 256)
    return img.astype(np.uint8)


def resave(img: np.ndarray) -> np.ndarray:
    """Same photo, re-saved: brighter, a little noise, downscaled by 2."""
    rng = np.random.default_rng(99)
    out = np.clip(img.astype(float) * 1.05 + 6 + rng.normal(0, 2, img.shape), 0, 255)
    return out[::2, ::2].astype(np.uint8)


def add(s, gid, data):
    s.add(Evidence(grievance_id=gid, officer_id="O1", sha256=sha256_bytes(data), phash=image_dhash(data)))
    s.commit()


def test_png_roundtrip_gray_and_rgb():
    g = scene(1)
    assert np.array_equal(decode_image(encode_png(g)), g)
    rgb = np.stack([g, 255 - g, g // 2], axis=-1)
    assert np.array_equal(decode_image(encode_png(rgb)), rgb)


def test_ppm_decodes():
    g = scene(2, 16, 24)
    data = b"P5\n24 16\n255\n" + g.tobytes()
    assert np.array_equal(decode_image(data), g)


def test_sha256_stored(session):
    data = encode_png(scene(3))
    add(session, "NS-000001", data)
    assert session.get(Evidence, 1).sha256 == sha256_bytes(data) and len(sha256_bytes(data)) == 64


def test_exact_reuse_detected_across_cases(session):
    data = encode_png(scene(4))
    add(session, "NS-000001", data)
    hits = find_reuse(session, sha256_bytes(data), image_dhash(data), exclude_grievance="NS-000002")
    assert hits == [{"grievance_id": "NS-000001", "kind": "exact", "distance": 0}]
    assert find_reuse(session, sha256_bytes(data), image_dhash(data), exclude_grievance="NS-000001") == []


def test_near_duplicate_image_detected(session):
    original = scene(5)
    add(session, "NS-000001", encode_png(original))
    copy = encode_png(resave(original))
    hits = find_reuse(session, sha256_bytes(copy), image_dhash(copy), exclude_grievance="NS-000002")
    assert len(hits) == 1 and hits[0]["kind"] == "near" and hits[0]["grievance_id"] == "NS-000001"


def test_different_image_not_flagged(session):
    add(session, "NS-000001", encode_png(scene(6)))
    other = encode_png(scene(7))
    assert find_reuse(session, sha256_bytes(other), image_dhash(other), exclude_grievance="NS-000002") == []


def test_undecodable_file_has_no_dhash():
    assert image_dhash(b"not an image at all") is None
