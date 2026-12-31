"""GIS hotspot aggregation: H3 cells from locality/taluka centroids only; sensitive cases never below taluka (RULE-6)."""
from collections import Counter, defaultdict

import h3
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus
from app.domain.models import DomainConfig

_CLOSED = {GrievanceStatus.CLOSED}
_PRIORITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}


def _centroids(domain: DomainConfig) -> tuple[dict[tuple[str, str], tuple[float, float]], dict[str, tuple[float, float]]]:
    by_loc: dict[tuple[str, str], tuple[float, float]] = {}
    by_taluka_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for loc in domain.localities:
        by_loc[(loc.taluka.lower(), loc.locality.lower())] = (loc.lat, loc.lon)
        by_taluka_pts[loc.taluka.lower()].append((loc.lat, loc.lon))
    by_taluka = {
        t: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        for t, pts in by_taluka_pts.items()
    }
    for p in domain.places:  # talukas outside the district: citizens may name them too
        if p.lat is not None and p.lon is not None:
            by_taluka.setdefault(p.id.lower(), (p.lat, p.lon))
    return by_loc, by_taluka


def hotspots(session: Session, domain: DomainConfig, res: int = 7) -> dict:
    by_loc, by_taluka = _centroids(domain)
    rows = session.exec(select(Grievance).where(Grievance.domain == domain.name)).all()

    cell_rows: dict[str, list[Grievance]] = defaultdict(list)
    taluka_totals: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "open_count": 0, "sensitive_count": 0})

    for g in rows:
        t_stat = taluka_totals[g.taluka]
        t_stat["count"] += 1
        if g.status not in _CLOSED:
            t_stat["open_count"] += 1
        if g.sensitive or g.category_id is None:
            t_stat["sensitive_count"] += 1
            continue  # RULE-6: sensitive cases never located below taluka level

        pt = None
        if g.locality:
            pt = by_loc.get((g.taluka.lower(), g.locality.lower()))
        if pt is None:
            pt = by_taluka.get(g.taluka.lower())
        if pt is None:
            continue
        cell = h3.latlng_to_cell(pt[0], pt[1], res)
        cell_rows[cell].append(g)

    cells = []
    for cell, items in cell_rows.items():
        lat, lon = h3.cell_to_latlng(cell)
        boundary = [[float(p[0]), float(p[1])] for p in h3.cell_to_boundary(cell)]
        open_items = [x for x in items if x.status not in _CLOSED]
        top_pri = max((x.priority for x in items), key=lambda p: _PRIORITY_RANK.get(p, 0))
        cat_counts = Counter(domain.categories[x.category_id].category for x in items if x.category_id in domain.categories)
        top_cat = cat_counts.most_common(1)[0][0] if cat_counts else "Uncategorised"
        taluka = Counter(x.taluka for x in items).most_common(1)[0][0]
        incidents = {x.incident_id for x in items if x.incident_id}
        cells.append({
            "cell": cell,
            "center": [round(lat, 5), round(lon, 5)],
            "boundary": boundary,
            "taluka": taluka,
            "count": len(items),
            "open_count": len(open_items),
            "incident_count": len(incidents),
            "priority": top_pri,
            "top_category": top_cat,
        })

    taluka_summary = []
    for taluka, stat in sorted(taluka_totals.items()):
        c_pt = by_taluka.get(taluka.lower())
        taluka_summary.append({
            "taluka": taluka,
            "center": [round(c_pt[0], 5), round(c_pt[1], 5)] if c_pt else None,
            **stat,
        })
    return {"resolution": res, "cells": cells, "taluka_summary": taluka_summary}
