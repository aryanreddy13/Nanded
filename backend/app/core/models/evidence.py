"""Closure evidence (plan Task 3.3): files stay in the local evidence store (never in Langfuse, logs or public
APIs, RULE-6); only their SHA-256 (exact reuse) and dHash (near reuse) are compared across cases.

Images are decoded with the stdlib (PNG 8-bit gray/gray+alpha/RGB/RGBA, binary PGM/PPM); Pillow, when installed,
covers JPEG and the rest. A file that cannot be decoded keeps its SHA-256 and has no dHash. Matches are
recommendations (RULE-7): reuse is a red flag for a human, never a verdict."""
import hashlib
import io
import math
import struct
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sqlmodel import Session, select

from app.db.models import Evidence
from app.evidence.dhash import NEAR_DUPLICATE_BITS, dhash, hamming

ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".ppm", ".pgm", ".webp"}
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
STDLIB_PNG_MAX_PIXELS = 4_000_000  # pure-Python unfiltering is slow; larger photos need Pillow (else no dHash)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}  # PNG colour type -> samples per pixel (8-bit only)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store(root: Path, grievance_id: str, filename: str, data: bytes) -> Path:
    """Content-addressed: <root>/<grievance_id>/<sha256><suffix>. The name never comes from user input."""
    suffix = Path(filename or "").suffix.lower()
    suffix = suffix if suffix in ALLOWED_SUFFIXES else ".bin"
    folder = root / grievance_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sha256_bytes(data)}{suffix}"
    path.write_bytes(data)
    return path


# ---------------------------------------------------------------- decoding


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def _decode_png(data: bytes) -> np.ndarray:
    pos, idat, header = 8, [], None
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    if header is None:
        raise ValueError("PNG without IHDR")
    w, h, depth, ctype, _, _, interlace = header
    if depth != 8 or ctype not in _CHANNELS or interlace or w * h > STDLIB_PNG_MAX_PIXELS:
        raise ValueError("unsupported PNG (8-bit, non-interlaced gray/RGB only without Pillow)")
    bpp = _CHANNELS[ctype]
    stride = w * bpp
    raw = zlib.decompress(b"".join(idat))
    if len(raw) < h * (stride + 1):
        raise ValueError("truncated PNG")
    out = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=y * (stride + 1) + 1).astype(np.int32)
        if f == 0:
            cur = line
        elif f == 2:
            cur = (line + prev) & 0xFF
        elif f in (1, 3, 4):
            cur = line.copy()
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                if f == 1:
                    cur[i] = (cur[i] + a) & 0xFF
                elif f == 3:
                    cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 0xFF
                else:
                    c = prev[i - bpp] if i >= bpp else 0
                    cur[i] = (cur[i] + _paeth(int(a), int(prev[i]), int(c))) & 0xFF
        else:
            raise ValueError("bad PNG filter")
        out[y] = cur
        prev = cur
    img = out.reshape(h, w, bpp) if bpp > 1 else out
    return img[..., 0] if bpp == 2 else img


def _decode_pnm(data: bytes) -> np.ndarray:
    fields, pos = [], 2
    while len(fields) < 3:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        end = pos
        while not data[end:end + 1].isspace():
            end += 1
        fields.append(int(data[pos:end]))
        pos = end
    w, h, maxval = fields
    if maxval > 255 or w * h > MAX_PIXELS:
        raise ValueError("unsupported PNM")
    ch = 3 if data[:2] == b"P6" else 1
    px = np.frombuffer(data, dtype=np.uint8, count=w * h * ch, offset=pos + 1)
    return px.reshape(h, w, ch) if ch == 3 else px.reshape(h, w)


def decode_image(data: bytes) -> np.ndarray:
    if data.startswith(PNG_SIGNATURE):
        try:
            return _decode_png(data)
        except ValueError:
            pass  # fall through to Pillow
    elif data[:2] in (b"P5", b"P6"):
        return _decode_pnm(data)
    try:
        import io

        from PIL import Image  # optional: JPEG, WebP, palette PNG
    except ImportError as e:
        raise ValueError("cannot decode this image without Pillow") from e
    with Image.open(io.BytesIO(data)) as im:
        return np.asarray(im.convert("L"))


def encode_png(img: np.ndarray) -> bytes:
    """Minimal 8-bit PNG writer (gray or RGB), for tests and demo evidence."""
    a = np.ascontiguousarray(np.asarray(img, dtype=np.uint8))
    h, w = a.shape[:2]
    ctype = 0 if a.ndim == 2 else 2
    rows = b"".join(b"\x00" + a[y].tobytes() for y in range(h))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def image_dhash(data: bytes) -> str | None:
    """64-bit dHash as 16 hex digits, or None when the file is not a decodable image."""
    try:
        return f"{dhash(decode_image(data)):016x}"
    except (ValueError, zlib.error, struct.error, IndexError, OSError):
        return None


# ---------------------------------------------------------------- EXIF metadata


@dataclass(frozen=True)
class ExifData:
    """GPS coordinates and capture timestamp parsed from image EXIF (stdlib or optional Pillow)."""
    lat: float | None = None
    lon: float | None = None
    taken_at: datetime | None = None


def _to_float(v) -> float | None:
    if isinstance(v, (tuple, list)) and len(v) == 2:
        num, den = v
        return None if den == 0 else float(num) / float(den)
    try:
        f = float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return f if math.isfinite(f) else None


def _dms_to_deg(vals, ref: str | bytes | None, *, max_abs: float) -> float | None:
    if not vals or len(vals) != 3 or ref is None:
        return None
    r = ref.decode("ascii", "ignore") if isinstance(ref, (bytes, bytearray)) else str(ref)
    r = r.strip("\x00 ").upper()
    if r not in ("N", "S", "E", "W"):
        return None
    parts = [_to_float(x) for x in vals]
    if any(p is None for p in parts):
        return None
    deg = parts[0] + parts[1] / 60.0 + parts[2] / 3600.0
    if r in ("S", "W"):
        deg = -deg
    return round(deg, 7) if math.isfinite(deg) and abs(deg) <= max_abs else None


def _parse_offset(offset_str: str | bytes | None) -> timezone:
    if not offset_str:
        return timezone.utc
    s = offset_str.decode("ascii", "ignore") if isinstance(offset_str, (bytes, bytearray)) else str(offset_str)
    s = s.strip("\x00 ")
    if s.upper() == "Z":
        return timezone.utc
    if len(s) == 6 and s[0] in ("+", "-") and s[3] == ":":
        try:
            sign = 1 if s[0] == "+" else -1
            hh, mm = int(s[1:3]), int(s[4:6])
            if hh <= 23 and mm <= 59:
                return timezone(sign * timedelta(hours=hh, minutes=mm))
        except ValueError:
            pass
    return timezone.utc


def _parse_exif_datetime(dt_raw: str | bytes | None, offset_raw: str | bytes | None = None) -> datetime | None:
    if not dt_raw:
        return None
    s = dt_raw.decode("ascii", "ignore") if isinstance(dt_raw, (bytes, bytearray)) else str(dt_raw)
    s = s.strip("\x00 ")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=_parse_offset(offset_raw))
        except ValueError:
            continue
    return None


def _gps_datetime(gps_ifd: dict) -> datetime | None:
    d_raw, t_raw = gps_ifd.get(0x001D), gps_ifd.get(0x0007)
    if not d_raw or not t_raw or len(t_raw) != 3:
        return None
    d_str = d_raw.decode("ascii", "ignore") if isinstance(d_raw, (bytes, bytearray)) else str(d_raw)
    hms = [_to_float(x) for x in t_raw]
    if any(x is None for x in hms):
        return None
    try:
        base = datetime.strptime(d_str.strip("\x00 "), "%Y:%m:%d").replace(tzinfo=timezone.utc)
        return base + timedelta(hours=hms[0], minutes=hms[1], seconds=hms[2])
    except ValueError:
        return None


def _gps_coords(gps_ifd: dict) -> tuple[float | None, float | None]:
    lat = _dms_to_deg(gps_ifd.get(0x0002), gps_ifd.get(0x0001), max_abs=90.0)
    lon = _dms_to_deg(gps_ifd.get(0x0004), gps_ifd.get(0x0003), max_abs=180.0)
    if lat is None or lon is None:
        return None, None
    return lat, lon


def _extract_exif_pillow(data: bytes) -> ExifData:
    from PIL import Image  # optional extra

    with Image.open(io.BytesIO(data)) as im:
        exif = im.getexif()
        if not exif:
            return ExifData()
        exif_ifd = exif.get_ifd(0x8769) or {}
        gps_ifd = exif.get_ifd(0x8825) or {}
        dt_raw = (exif_ifd.get(0x9003) or exif.get(0x9003)
                  or exif_ifd.get(0x9004) or exif.get(0x9004) or exif.get(0x0132))
        off_raw = exif_ifd.get(0x9011) or exif.get(0x9011) or exif_ifd.get(0x9010) or exif.get(0x9010)
        taken_at = _parse_exif_datetime(dt_raw, off_raw) or _gps_datetime(gps_ifd)
        lat, lon = _gps_coords(gps_ifd)
        return ExifData(lat=lat, lon=lon, taken_at=taken_at)


_TIFF_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}


def _read_ifd(tiff: bytes, offset: int, bo: str) -> dict[int, object]:
    if offset <= 0 or offset + 2 > len(tiff):
        return {}
    count = struct.unpack_from(f"{bo}H", tiff, offset)[0]
    out: dict[int, object] = {}
    for i in range(count):
        pos = offset + 2 + i * 12
        if pos + 12 > len(tiff):
            break
        tag, typ, cnt, val_off = struct.unpack_from(f"{bo}HHII", tiff, pos)
        unit = _TIFF_SIZES.get(typ)
        if unit is None or cnt > 1024:
            continue
        total = unit * cnt
        raw_pos = pos + 8 if total <= 4 else val_off
        if raw_pos < 0 or raw_pos + total > len(tiff):
            continue
        raw = tiff[raw_pos:raw_pos + total]
        if typ == 2:
            out[tag] = raw.split(b"\x00", 1)[0].decode("ascii", "ignore")
        elif typ == 3:
            vals = struct.unpack_from(f"{bo}{cnt}H", raw)
            out[tag] = vals[0] if cnt == 1 else list(vals)
        elif typ == 4:
            vals = struct.unpack_from(f"{bo}{cnt}I", raw)
            out[tag] = vals[0] if cnt == 1 else list(vals)
        elif typ in (5, 10):
            fmt = "I" if typ == 5 else "i"
            vals = [(struct.unpack_from(f"{bo}{fmt}", raw, j * 8)[0],
                     struct.unpack_from(f"{bo}{fmt}", raw, j * 8 + 4)[0]) for j in range(cnt)]
            out[tag] = vals[0] if cnt == 1 else vals
    return out


def _parse_tiff_exif(tiff: bytes) -> ExifData:
    if len(tiff) < 8:
        return ExifData()
    endian = tiff[:2]
    if endian == b"II":
        bo = "<"
    elif endian == b"MM":
        bo = ">"
    else:
        return ExifData()
    magic, ifd0_off = struct.unpack_from(f"{bo}HI", tiff, 2)
    if magic != 42:
        return ExifData()
    ifd0 = _read_ifd(tiff, ifd0_off, bo)
    exif_ptr = ifd0.get(0x8769)
    gps_ptr = ifd0.get(0x8825)
    exif_ifd = _read_ifd(tiff, exif_ptr, bo) if isinstance(exif_ptr, int) else {}
    gps_ifd = _read_ifd(tiff, gps_ptr, bo) if isinstance(gps_ptr, int) else {}
    dt_raw = exif_ifd.get(0x9003) or exif_ifd.get(0x9004) or ifd0.get(0x0132)
    off_raw = exif_ifd.get(0x9011) or exif_ifd.get(0x9010)
    taken_at = _parse_exif_datetime(dt_raw, off_raw) or _gps_datetime(gps_ifd)
    lat, lon = _gps_coords(gps_ifd)
    return ExifData(lat=lat, lon=lon, taken_at=taken_at)


def _extract_exif_stdlib(data: bytes) -> ExifData:
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return _parse_tiff_exif(data)
    if data[:2] != b"\xff\xd8":
        return ExifData()
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1
        if marker in (0xD9, 0xDA):  # EOI or SOS
            break
        if marker == 0x00 or 0xD0 <= marker <= 0xD8:
            continue
        if pos + 2 > len(data):
            break
        seg_len = struct.unpack_from(">H", data, pos)[0]
        if seg_len < 2 or pos + seg_len > len(data):
            break
        seg = data[pos + 2:pos + seg_len]
        if marker == 0xE1 and seg.startswith(b"Exif\x00\x00"):
            return _parse_tiff_exif(seg[6:])
        pos += seg_len
    return ExifData()


def extract_exif(data: bytes) -> ExifData:
    """Read GPS and capture timestamp from photo EXIF (Pillow optional, stdlib fallback)."""
    try:
        return _extract_exif_pillow(data)
    except ImportError:
        return _extract_exif_stdlib(data)
    except Exception:
        return _extract_exif_stdlib(data)


# ---------------------------------------------------------------- reuse


def find_reuse(session: Session, sha256: str, phash: str | None, exclude_grievance: str) -> list[dict]:
    """Evidence already used on another grievance: exact (same bytes) or near (dHash Hamming distance within
    NEAR_DUPLICATE_BITS: the same photo re-saved, resized or brightened)."""
    out, seen = [], set()
    for e in session.exec(select(Evidence).where(Evidence.sha256 == sha256, Evidence.grievance_id != exclude_grievance)):
        if e.grievance_id not in seen:
            seen.add(e.grievance_id)
            out.append({"grievance_id": e.grievance_id, "kind": "exact", "distance": 0})
    if phash:
        mine = int(phash, 16)
        for e in session.exec(select(Evidence).where(Evidence.phash.is_not(None),
                                                     Evidence.grievance_id != exclude_grievance)):
            if e.grievance_id in seen:
                continue
            d = hamming(mine, int(e.phash, 16))
            if d <= NEAR_DUPLICATE_BITS:
                seen.add(e.grievance_id)
                out.append({"grievance_id": e.grievance_id, "kind": "near", "distance": d})
    return out
