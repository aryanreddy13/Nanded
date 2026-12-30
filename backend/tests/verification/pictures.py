"""Made-up photos: a road with stones, seen from one place. `hole` is what was complained about."""
import io
from datetime import datetime

import numpy as np
from PIL import Image


def road(seed: int = 1, hole: bool = False, w: int = 480, h: int = 360) -> np.ndarray:
    r = np.random.default_rng(seed)
    a = np.asarray(Image.fromarray(r.integers(40, 215, (12, 16), dtype=np.uint8)).resize((w, h), Image.Resampling.BICUBIC), dtype=float)
    for _ in range(60):
        y, x, s = r.integers(0, h - 30), r.integers(0, w - 30), r.integers(6, 28)
        a[y:y + s, x:x + s] += r.integers(-70, 70)
    if hole:
        yy, xx = np.mgrid[0:h, 0:w]
        a[((yy - h * .55) / (h * .24)) ** 2 + ((xx - w * .5) / (w * .24)) ** 2 < 1] = 15
    return np.clip(a, 0, 255).astype(np.uint8)


def jpeg(a: np.ndarray, *, quality: int = 90, spot: tuple[float, float] | None = None, taken: datetime | None = None, offset: str | None = None,
         software: str | None = None, device: str | None = None) -> bytes:
    exif = Image.Exif()
    if device:
        exif[0x010F], exif[0x0110] = device.split(" ", 1)
    if software:
        exif[0x0131] = software
    if taken:
        shot = exif.get_ifd(0x8769)
        shot[0x9003] = f"{taken:%Y:%m:%d %H:%M:%S}"
        if offset:
            shot[0x9011] = offset
    if spot:
        gps = exif.get_ifd(0x8825)
        dms = lambda v: (float(int(v)), float(int(v % 1 * 60)), round(v * 3600 % 60, 3))  # noqa: E731
        gps[1], gps[2], gps[3], gps[4] = "N" if spot[0] >= 0 else "S", dms(abs(spot[0])), "E" if spot[1] >= 0 else "W", dms(abs(spot[1]))
    out = io.BytesIO()
    Image.fromarray(a).save(out, "JPEG", quality=quality, exif=exif)
    return out.getvalue()


def resized(a: np.ndarray, share: float) -> np.ndarray:
    return np.asarray(Image.fromarray(a).resize((round(a.shape[1] * share), round(a.shape[0] * share))))
