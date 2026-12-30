"""What an uploaded file says about itself: its real type, and the details a camera writes into a photo.

These details help a person; they prove nothing. A position can be faked, a phone's clock can be wrong, and most
messengers remove everything. A missing detail is therefore never held against anyone."""
import io
import re
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

MAX_PIXELS = 60_000_000
SUFFIX = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/x-portable-anymap": ".ppm", "application/pdf": ".pdf"}
_EXIF, _GPS = 0x8769, 0x8825


@dataclass(frozen=True)
class PhotoDetails:
    width: int | None = None
    height: int | None = None
    lat: float | None = None
    lon: float | None = None
    taken_at: datetime | None = None
    device: str | None = None
    software: str | None = None
    quantisation: float | None = None  # mean of the JPEG table; high: strongly compressed


def media_type(data: bytes) -> str | None:
    """From the first bytes. The name and the type the browser sends are not trusted."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:2] in (b"P5", b"P6") and data[2:3].isspace():
        return "image/x-portable-anymap"
    return "application/pdf" if data[:5] == b"%PDF-" else None


def _text(value) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    text = re.sub(r"[^\w .,:()+/-]", "", str(value or "")).strip()[:80]
    return text or None


def _degrees(parts, ref, limit: float) -> float | None:
    try:
        d, m, s = (float(p) for p in parts)
        value = (d + m / 60 + s / 3600) * (-1 if _text(ref) in ("S", "W") else 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return value if abs(value) <= limit else None  # also refuses NaN


def _moment(text, offset, local_minutes: int) -> datetime | None:
    """Cameras write local time, and only newer ones say which; without it the time is taken as that of the district."""
    try:
        t = datetime.strptime(_text(text) or "", "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    m = re.fullmatch(r"([+-])(\d\d):(\d\d)", _text(offset) or "")
    minutes = (int(m[2]) * 60 + int(m[3])) * (-1 if m[1] == "-" else 1) if m else local_minutes
    return (t - timedelta(minutes=minutes)).replace(tzinfo=timezone.utc)


def read_details(data: bytes, local_minutes: int = 330) -> PhotoDetails | None:
    """None: this is not a photo that can be read."""
    from PIL import Image

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # damaged details are simply missing
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > MAX_PIXELS:
                    return None
                width, height, tables = im.width, im.height, getattr(im, "quantization", None)
                try:
                    exif = im.getexif()
                    shot, gps, base = dict(exif.get_ifd(_EXIF)), dict(exif.get_ifd(_GPS)), dict(exif)
                except Exception:  # damaged details never make the photo itself unusable
                    shot, gps, base = {}, {}, {}
                im.load()  # a file that is cut off fails here
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    lat, lon = _degrees(gps.get(2), gps.get(1), 90), _degrees(gps.get(4), gps.get(3), 180)
    if lat is None or lon is None or (lat, lon) == (0, 0):  # 0, 0: the camera had no position
        lat = lon = None
    table = next(iter(tables.values()), None) if tables else None
    return PhotoDetails(width, height, lat, lon, _moment(shot.get(0x9003) or base.get(0x0132), shot.get(0x9011), local_minutes),
                        " ".join(x for x in (_text(base.get(0x010F)), _text(base.get(0x0110))) if x) or None, _text(base.get(0x0131)),
                        sum(table) / len(table) if table else None)
