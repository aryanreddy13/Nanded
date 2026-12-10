"""Task 3.3: evidence hashing. SHA-256 for exact reuse, dHash (numpy, stdlib PNG/PPM decoding; Pillow optional)
for near reuse across cases."""
import struct
import sys
import types
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.core.models.evidence import (
    ExifData, decode_image, encode_png, extract_exif, find_reuse, image_dhash, sha256_bytes,
)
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


def make_exif_jpeg(*, lat: float | None = None, lon: float | None = None,
                   dt_str: str | None = None, offset_str: str | None = None,
                   endian: str = "II") -> bytes:
    """Build a minimal valid JPEG containing an APP1 TIFF EXIF segment (no Pillow required)."""
    bo = "<" if endian == "II" else ">"

    def rational(val: float) -> bytes:
        aval = abs(val)
        deg = int(aval)
        rem = (aval - deg) * 60.0
        mins = int(rem)
        sec = round((rem - mins) * 60.0 * 10000)
        return struct.pack(f"{bo}IIIIII", deg, 1, mins, 1, sec, 10000)

    def pack_ifd(entries: list[tuple[int, int, int, bytes]], base_offset: int) -> tuple[bytes, bytes]:
        ifd_size = 2 + len(entries) * 12 + 4
        data_offset = base_offset + ifd_size
        head = bytearray(struct.pack(f"{bo}H", len(entries)))
        extra = bytearray()
        for tag, typ, count, raw in sorted(entries):
            if len(raw) <= 4:
                val_field = raw.ljust(4, b"\x00")
            else:
                val_field = struct.pack(f"{bo}I", data_offset + len(extra))
                extra.extend(raw)
            head.extend(struct.pack(f"{bo}HHI", tag, typ, count) + val_field)
        head.extend(struct.pack(f"{bo}I", 0))
        return bytes(head), bytes(extra)

    ifd0_entries: list[tuple[int, int, int, bytes]] = []
    exif_entries: list[tuple[int, int, int, bytes]] = []
    gps_entries: list[tuple[int, int, int, bytes]] = []
    if dt_str:
        b = dt_str.encode("ascii") + b"\x00"
        exif_entries.append((0x9003, 2, len(b), b))
    if offset_str:
        b = offset_str.encode("ascii") + b"\x00"
        exif_entries.append((0x9011, 2, len(b), b))
    if lat is not None and lon is not None:
        lat_ref = (b"N\x00" if lat >= 0 else b"S\x00")
        lon_ref = (b"E\x00" if lon >= 0 else b"W\x00")
        gps_entries.extend([
            (0x0001, 2, 2, lat_ref),
            (0x0002, 5, 3, rational(lat)),
            (0x0003, 2, 2, lon_ref),
            (0x0004, 5, 3, rational(lon)),
        ])

    # Layout: 8-byte TIFF header | IFD0 | ExifIFD | GPSIFD
    if exif_entries:
        ifd0_entries.append((0x8769, 4, 1, b"\x00\x00\x00\x00"))  # placeholder
    if gps_entries:
        ifd0_entries.append((0x8825, 4, 1, b"\x00\x00\x00\x00"))  # placeholder

    ifd0_off = 8
    h0, e0 = pack_ifd(ifd0_entries, ifd0_off)
    cur = ifd0_off + len(h0) + len(e0)
    exif_bytes = b""
    exif_off = cur
    if exif_entries:
        hx, ex = pack_ifd(exif_entries, exif_off)
        exif_bytes = hx + ex
        cur += len(exif_bytes)
    gps_bytes = b""
    gps_off = cur
    if gps_entries:
        hg, eg = pack_ifd(gps_entries, gps_off)
        gps_bytes = hg + eg

    final_ifd0 = []
    if exif_entries:
        final_ifd0.append((0x8769, 4, 1, struct.pack(f"{bo}I", exif_off)))
    if gps_entries:
        final_ifd0.append((0x8825, 4, 1, struct.pack(f"{bo}I", gps_off)))
    h0, e0 = pack_ifd(final_ifd0, ifd0_off)

    tiff = endian.encode("ascii") + struct.pack(f"{bo}HI", 42, ifd0_off) + h0 + e0 + exif_bytes + gps_bytes
    app1_body = b"Exif\x00\x00" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1_body) + 2) + app1_body + b"\xff\xd9"


@pytest.mark.parametrize("endian", ["II", "MM"])
def test_extract_exif_gps_and_timestamp_stdlib(endian):
    jpeg = make_exif_jpeg(lat=19.1383, lon=77.3210, dt_str="2026:12:05 14:30:00",
                          offset_str="+05:30", endian=endian)
    meta = extract_exif(jpeg)
    assert meta.lat == pytest.approx(19.1383, abs=1e-4)
    assert meta.lon == pytest.approx(77.3210, abs=1e-4)
    assert meta.taken_at == datetime(2026, 12, 5, 14, 30, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def test_extract_exif_south_west_and_naive_utc():
    jpeg = make_exif_jpeg(lat=-12.5, lon=-45.25, dt_str="2026:12:05 09:00:00")
    meta = extract_exif(jpeg)
    assert meta.lat == pytest.approx(-12.5, abs=1e-4)
    assert meta.lon == pytest.approx(-45.25, abs=1e-4)
    assert meta.taken_at == datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)


def test_extract_exif_missing_or_corrupt_returns_empty():
    assert extract_exif(encode_png(scene(1))) == ExifData()
    assert extract_exif(b"\xff\xd8\xff\xe1\x00\x08Exif\x00\x00\xff\xd9") == ExifData()
    assert extract_exif(b"not-an-image") == ExifData()


def test_extract_exif_uses_pillow_when_available(monkeypatch):
    class FakeExif:
        def get(self, tag, default=None):
            return {0x9003: "2026:12:05 10:15:00"}.get(tag, default)

        def get_ifd(self, tag):
            if tag == 0x8825:
                return {1: "N", 2: ((19, 1), (8, 1), (18, 1)), 3: "E", 4: ((77, 1), (19, 1), (15, 1))}
            return {}

    class FakeIm:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def getexif(self):
            return FakeExif()

    fake_image_mod = types.SimpleNamespace(open=lambda _bio: FakeIm())
    fake_pil = types.SimpleNamespace(Image=fake_image_mod)
    monkeypatch.setitem(sys.modules, "PIL", fake_pil)
    monkeypatch.setitem(sys.modules, "PIL.Image", fake_image_mod)

    meta = extract_exif(b"any-bytes-handled-by-pillow")
    assert meta.lat == pytest.approx(19 + 8 / 60 + 18 / 3600, abs=1e-5)
    assert meta.lon == pytest.approx(77 + 19 / 60 + 15 / 3600, abs=1e-5)
    assert meta.taken_at == datetime(2026, 12, 5, 10, 15, 0, tzinfo=timezone.utc)
