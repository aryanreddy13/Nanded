"""Closure evidence (plan Task 3.3): files stay in the local evidence store (never in Langfuse, logs or public
APIs, RULE-6); only their SHA-256 (exact reuse) and dHash (near reuse) are compared across cases.

Images are decoded with the stdlib (PNG 8-bit gray/gray+alpha/RGB/RGBA, binary PGM/PPM); Pillow, when installed,
covers JPEG and the rest. A file that cannot be decoded keeps its SHA-256 and has no dHash. Matches are
recommendations (RULE-7): reuse is a red flag for a human, never a verdict."""
import hashlib
import struct
import zlib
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


def report_fingerprint(grievance_id: str, officer_id: str, action_text: str, photos: list[str]) -> str:
    """The same for the same note and photos, whatever the spacing, letter case or order of the photos."""
    note = " ".join(action_text.lower().split())
    return sha256_bytes("\n".join([grievance_id, officer_id, note, *sorted(set(photos))]).encode())


def find_file(root: Path, grievance_id: str, sha256: str) -> Path | None:
    return next(iter((root / grievance_id).glob(f"{sha256}.*")), None)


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
