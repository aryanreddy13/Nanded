"""Duplicate detection (spec 5.7, plan Tasks 2.1-2.2).

Narrowing first, scoring second: candidates share the department, an H3 neighbourhood (cell + ring 1) or, with no
coordinates, the taluka, and the current or previous SLA-sized time window. Scores are FCAW `duplicate` results and
only ever produce SUGGESTIONS: linking needs a human (RULE-4); sensitive pairs raise a pattern alert to the protected
department instead of a duplicate review item.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import h3
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus
from app.domain.models import DomainConfig

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def cell_for(lat: float, lon: float, res: int) -> str:
    return h3.latlng_to_cell(float(lat), float(lon), int(res))


def locality_coords(domain: DomainConfig, taluka: str | None, locality: str | None) -> tuple[float, float] | None:
    if not locality:
        return None
    t, l = (taluka or "").strip().casefold(), locality.strip().casefold()
    for loc in domain.localities:
        if loc.locality.casefold() == l and (not t or loc.taluka.casefold() == t):
            return loc.lat, loc.lon
    return None


def grievance_cell(g: Grievance, domain: DomainConfig) -> str | None:
    """GPS when present, else the locality's (synthetic) coordinates, else None (taluka fallback)."""
    res = domain.duplicates.h3_resolution
    if g.lat is not None and g.lon is not None:
        return cell_for(g.lat, g.lon, res)
    coords = locality_coords(domain, g.taluka, g.locality)
    return cell_for(*coords, res) if coords else None


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def time_window(submitted_at: datetime, sla_days: int) -> int:
    """Window index = whole days since epoch // max(1, sla_days)."""
    return (_aware(submitted_at) - _EPOCH).days // max(1, int(sla_days))


def _fp(*parts: object) -> str:
    return hashlib.sha256("|".join("" if p is None else str(p) for p in parts).encode("utf-8")).hexdigest()


def place_key(g: Grievance) -> str:
    return g.h3_cell or f"{(g.taluka or '').casefold()}/{(g.locality or '').casefold()}"


def same_issue_fp(category_id: str | None, cell_or_locality: str, window: int) -> str:
    return _fp("issue", category_id, cell_or_locality, window)


def same_person_fp(citizen_hmac: str | None, category_id: str | None, cell_or_locality: str, window: int) -> str | None:
    if not citizen_hmac:
        return None  # anonymous / identity-hidden reports are never collapsed
    return _fp("person", citizen_hmac, category_id, cell_or_locality, window)


def fingerprint(g: Grievance, domain: DomainConfig) -> None:
    """Fill h3_cell and both fingerprints on a grievance (before it is persisted)."""
    cat = domain.categories.get(g.category_id) if g.category_id else None
    g.h3_cell = grievance_cell(g, domain)
    if cat is None:
        g.same_issue_fp = g.same_person_fp = None
        return
    w = time_window(g.submitted_at, cat.sla_days)
    g.same_issue_fp = same_issue_fp(cat.category_id, place_key(g), w)
    g.same_person_fp = same_person_fp(g.citizen_hmac, cat.category_id, place_key(g), w)


def candidates(session: Session, g: Grievance, domain: DomainConfig) -> list[Grievance]:
    """Same department, H3 cell or ring-1 neighbour (taluka when g has no cell), window w or w-1, not closed."""
    cat = domain.categories.get(g.category_id) if g.category_id else None
    if cat is None or not g.department_id:
        return []
    w = time_window(g.submitted_at, cat.sla_days)
    q = select(Grievance).where(Grievance.department_id == g.department_id, Grievance.id != g.id,
                                Grievance.status != GrievanceStatus.CLOSED)
    if g.h3_cell:
        q = q.where(Grievance.h3_cell.in_(list(h3.grid_disk(g.h3_cell, 1))))
    out = []
    for c in session.exec(q).all():
        if not g.h3_cell and (c.taluka or "").casefold() != (g.taluka or "").casefold():
            continue
        if time_window(c.submitted_at, cat.sla_days) not in (w, w - 1):  # windows sized by g's own SLA
            continue
        out.append(c)
    return sorted(out, key=lambda c: c.id)
