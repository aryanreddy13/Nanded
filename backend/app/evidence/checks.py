"""Comparing the photos of a reported repair (Extension 04).

Everything here is arithmetic on this computer; no photo leaves it. A finding says what a person should look at. It is no
proof of fraud, and nothing here can say that a repair was successful (RULE-3, RULE-7)."""
import io
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from app.domain.models import VerificationConfig
from app.evidence.metadata import PhotoDetails

PASS, FLAGGED, REVIEW, INSUFFICIENT, NOTE = "PASS", "FLAGGED", "MANUAL_REVIEW_REQUIRED", "INSUFFICIENT_EVIDENCE", "NOTE"
SIDE = 64

# What each finding leads to, unless config/<domain>/domain.yaml says otherwise.
RESULTS = {
    "reused_evidence": FLAGGED,       # the same or nearly the same photo belongs to another case
    "repeated_photo": FLAGGED,        # used for an earlier report of this case
    "same_before_after": FLAGGED,     # one picture for both stages
    "cropped_photo": FLAGGED,         # the photo after the repair is a part of an earlier one, or the other way round
    "geo_mismatch": FLAGGED,
    "bad_timestamps": FLAGGED,
    "photo_shows_problem": FLAGGED,
    "locations_disagree": REVIEW,     # the photo names another place than the officer's device
    "edited_in_program": REVIEW,
    "photo_check_failed": REVIEW,
    "no_evidence": INSUFFICIENT,
    "no_before_photo": INSUFFICIENT,  # only where the policy asks for a pair
    "unclear_photo": INSUFFICIENT,
    "one_photo_unclear": NOTE,        # others are clear
    "nothing_to_compare": NOTE,       # no photo from before the repair
    "no_location": NOTE,
    "no_capture_time": NOTE,
    "strongly_compressed": NOTE,      # normal after sending a photo by messenger
    "no_photo_needed": NOTE,          # the policy asks for a work note
}
NEXT = {PASS: "ask_citizen", FLAGGED: "compare_and_inspect", REVIEW: "supervisor_looks", INSUFFICIENT: "more_evidence_or_inspection"}


@dataclass
class Photo:
    """One picture in the comparison. `ref` is an Evidence id, or None for the citizen's photo."""
    data: bytes
    ref: int | None = None
    details: PhotoDetails | None = None
    reported: tuple[float, float] | None = None  # by the officer's device
    gray: np.ndarray | None = field(default=None, repr=False)

    def __post_init__(self):
        self.gray = grey(self.data)


@dataclass(frozen=True)
class Spot:
    lat: float
    lon: float
    km: float  # how far away a photo may be


def grey(data: bytes, side: int = 256) -> np.ndarray | None:
    """The picture upright, in grey, at most `side` long."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as im:
            im.draft("L", (side * 2, side * 2))
            im = ImageOps.exif_transpose(im).convert("L")
            im.thumbnail((side, side))
            return np.asarray(im, dtype=float)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _resize(a: np.ndarray, rows: int, cols: int) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.fromarray(a.astype(np.float32)).resize((cols, rows), Image.Resampling.BOX), dtype=float)


def correlation(a: np.ndarray, b: np.ndarray) -> float:
    """1: the same picture, whatever its size, brightness or contrast. 0: nothing in common, or nothing to see."""
    x, y = _resize(a, SIDE, SIDE), _resize(b, SIDE, SIDE)
    x, y = x - x.mean(), y - y.mean()
    size = np.sqrt((x * x).sum() * (y * y).sum())
    return float((x * y).sum() / size) if size > SIDE * SIDE else 0.0


def is_part_of(part: np.ndarray, whole: np.ndarray, limit: float) -> bool:
    """Whether one picture was cut out of the other. Looks for the part at every place and in several sizes. Finds plain
    cuts of about 40 to 95 % of the width; turned, mirrored or distorted ones are not found."""
    scale = SIDE / max(whole.shape)
    big = _resize(whole, max(8, round(whole.shape[0] * scale)), max(8, round(whole.shape[1] * scale)))
    for share in np.arange(0.40, 0.96, 0.02):
        w = round(big.shape[1] * share)
        h = round(w * part.shape[0] / part.shape[1])
        if w < 12 or h < 12 or h > big.shape[0]:
            continue
        small = _resize(part, h, w)
        small = small - small.mean()
        energy = (small * small).sum()
        if energy < h * w * 4:  # nearly one colour: it would fit anywhere
            continue
        windows = np.lib.stride_tricks.sliding_window_view(big, (h, w)).reshape(-1, h * w)
        windows = windows - windows.mean(axis=1, keepdims=True)
        size = np.sqrt((windows * windows).sum(axis=1) * energy)
        if (windows @ small.ravel() / np.maximum(size, 1e-9)).max() >= limit:
            return True
    return False


def is_clear(p: Photo, cfg: VerificationConfig) -> bool:
    if p.gray is None or (p.details and p.details.width and min(p.details.width, p.details.height) < cfg.min_side_px):
        return False
    g = p.gray
    if min(g.shape) < 3 or g.std() < cfg.min_contrast:
        return False
    edges = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(edges.var()) >= cfg.min_sharpness


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    from app.core.models.closure import haversine_km

    return haversine_km(*a, *b)


def examine(after: list[Photo], before: list[Photo], earlier: list[Photo], *, cfg: VerificationConfig, spot: Spot | None, since: datetime, now: datetime,
            reported_at: datetime | None, reused: list[dict], still_shows: bool | None, evidence_mode: str | None, hide_positions: bool) -> dict:
    """The report on one submission. `since`: the complaint, or the newest reopening: the repair cannot be older.
    `still_shows`: what the optional photo model recognised; None: it was not asked."""
    found: list[dict] = []

    def add(code: str, ref: int | None = None, **more) -> None:
        found.append({"code": code, "result": cfg.findings.get(code, RESULTS[code]), "evidence_id": ref, **more})

    for r in reused:
        add("reused_evidence", r.get("evidence_id"), case=r["grievance_id"], kind=r["kind"])
    files, slack = [], timedelta(minutes=cfg.clock_tolerance_minutes)
    clear = [is_clear(p, cfg) for p in after]
    for p, ok in zip(after, clear):
        d = p.details or PhotoDetails()
        own = (d.lat, d.lon) if d.lat is not None else None
        place, km = own or p.reported, None
        if place is None:
            where = "MISSING"
            add("no_location", p.ref)
        elif spot is None:
            where = "NOT_COMPARABLE"
        else:
            km = _km(place, (spot.lat, spot.lon))
            where = "CONSISTENT" if km <= spot.km else "INCONSISTENT"
            if where == "INCONSISTENT":
                add("geo_mismatch", p.ref)
        if own and p.reported and _km(own, p.reported) > (spot.km if spot else 2.0):
            add("locations_disagree", p.ref)
        taken = d.taken_at or reported_at
        if d.taken_at is None:
            add("no_capture_time", p.ref)
        when = "MISSING" if taken is None else "CONSISTENT" if since - slack <= taken <= now + slack else "INCONSISTENT"
        if when == "INCONSISTENT":
            add("bad_timestamps", p.ref)
        if d.software and any(e in d.software.casefold() for e in cfg.editors):
            add("edited_in_program", p.ref, program=d.software)
        if d.quantisation and d.quantisation > cfg.low_quality_table:
            add("strongly_compressed", p.ref)
        if not ok:
            add("one_photo_unclear" if any(clear) else "unclear_photo", p.ref)
        files.append({"evidence_id": p.ref, "clear": ok, "location": where, "location_from": None if place is None else "photo" if own else "device",
                      "km": None if km is None or hide_positions else round(km, 1), "time": when, "time_from": None if taken is None else "photo" if d.taken_at else "device",
                      "device": d.device})

    seen, same, cut, view = [p for p in after if p.gray is not None], False, False, 0.0
    for p in seen:
        for b in (b for b in before if b.gray is not None):
            c = correlation(p.gray, b.gray)
            view = max(view, c)
            if c >= cfg.same_photo_correlation or p.data == b.data:
                same = True
                add("same_before_after", p.ref, other=b.ref)
            elif is_part_of(p.gray, b.gray, cfg.crop_correlation) or is_part_of(b.gray, p.gray, cfg.crop_correlation):
                cut = True
                add("cropped_photo", p.ref, other=b.ref, of="before")
        for e in (e for e in earlier if e.gray is not None):
            if p.data == e.data or correlation(p.gray, e.gray) >= cfg.same_photo_correlation:
                add("repeated_photo", p.ref, other=e.ref)
            elif is_part_of(p.gray, e.gray, cfg.crop_correlation) or is_part_of(e.gray, p.gray, cfg.crop_correlation):
                add("cropped_photo", p.ref, other=e.ref, of="earlier")
    if not after:
        add("no_photo_needed" if evidence_mode == "officer_note" else "no_evidence")
    elif not before:
        add("no_before_photo" if evidence_mode == "before_after" and len(after) == 1 else "nothing_to_compare")
    if still_shows:
        add("photo_shows_problem")

    def worst(codes: list[dict]) -> str:
        return next((r for r in (FLAGGED, INSUFFICIENT, REVIEW) if any(f["result"] == r for f in codes)), PASS)

    pair = [f for f in found if f["code"] in ("same_before_after", "cropped_photo", "photo_shows_problem", "unclear_photo", "no_evidence", "no_before_photo") and f.get("of") != "earlier"]
    comparison = {
        # PASS: nothing suspicious in the pair. It never says that the repair is good; a person says that.
        "result": INSUFFICIENT if not after or not before else worst(pair) if worst(pair) != PASS else PASS if view >= cfg.same_view_correlation else REVIEW,
        "same_image": same, "cropped": cut, "same_view": "not_checked" if not before or not after else "likely" if view >= cfg.same_view_correlation else "cannot_tell",
        "issue_changed": "not_checked" if still_shows is None else "problem_still_recognised" if still_shows else "problem_not_recognised",
        "clear_enough": any(clear)}
    one = lambda key: next((s for s in ("INCONSISTENT", "CONSISTENT", "NOT_COMPARABLE") if any(f[key] == s for f in files)), "MISSING")  # noqa: E731
    result = worst(found)
    return {"result": result, "next_action": NEXT[result], "findings": found, "files": files, "comparison": comparison, "location": one("location"), "time": one("time"),
            "missing": sorted({f["code"] for f in found if f["code"] in ("no_location", "no_capture_time", "nothing_to_compare", "no_before_photo", "no_evidence")}),
            "duplicates": [f for f in found if f["code"] in ("reused_evidence", "repeated_photo", "same_before_after", "cropped_photo")], "label": "recommendation"}


def blocking(report: dict) -> list[str]:
    """Findings that send the report to a person."""
    return list(dict.fromkeys(f["code"] for f in report["findings"] if f["result"] != NOTE))
