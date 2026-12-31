"""The Taluka Head's map: how closely the departments work together, from the records that exist anyway.

Nothing is stored and nothing is changed here. Links come from department tasks, their order and their transfers
(Extension 03), from incidents and recurring places (Extension 06, with its own functions, so ten reports of one leak are
one incident) and from verified infrastructure connections. Confidential cases are left out and only counted.

Distance: four shares of a department's own work, each 0 to 100 points (share / full_share, at most 100), weighted. A
share does not grow with the number of cases. It says how much a department works with others, not how important or how
good it is."""
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

from sqlmodel import Session, func, or_, select

from app.core import hotspots_ext06 as hs
from app.core.dates import aware
from app.db.models import (AssetConnection, ClosureReport, DepartmentTask, Grievance, GrievanceStatus, HistoricalCase, InfrastructureAsset,
                           InspectionRecommendation, TaskDependency, TaskEvent, TaskStatus, TaskTransfer)
from app.domain.models import DomainConfig

STYLE = {"dependency": "solid", "shared": "dashed", "handoff": "dashed", "joint": "dashed", "resource": "dashed", "history": "dotted"}
SHOWN = 25  # records a panel lists


@dataclass
class Link:
    type: str
    a: str
    b: str
    units: dict[Any, float] = field(default_factory=dict)  # one entry per thing that connects them, with its weight
    open: int = 0
    confirmed: int = 0
    directions: Counter = field(default_factory=Counter)
    cases: set[str] = field(default_factory=set)
    departments: set[str] = field(default_factory=set)
    assets: dict[str, dict] = field(default_factory=dict)
    past: list = field(default_factory=list)
    last_at: datetime | None = None

    @property
    def id(self) -> str:
        return f"{self.type}~{self.a}~{self.b}"

    def add(self, key, at: datetime | None, cases=(), weight: float = 1.0, direction: tuple[str, str] | None = None, departments=()) -> None:
        self.units[key] = max(weight, self.units.get(key, 0))
        self.cases.update(cases)
        self.departments.update((self.a, self.b, *departments))
        if direction:
            self.directions[direction] += 1
        if at and (self.last_at is None or aware(at) > self.last_at):
            self.last_at = aware(at)


@dataclass
class Data:
    since: datetime
    cases: dict[str, Any]
    incidents: list[list[Any]]
    tasks: dict[str, Any]  # work and inspections of the cases shown
    dependencies: list[tuple[Any, Any]]
    transfers: list[Any]
    task_at: dict[str, datetime]
    links: dict[str, Link]
    departments: dict[str, dict]
    hotspots: list[dict]
    left_out: int
    updated_at: datetime | None


def collect(session: Session, domain: DomainConfig, talukas: tuple[str, ...], days: int, now: datetime) -> Data:
    """A fixed number of queries, however many cases there are."""
    cfg, since = domain.taluka_map, now - timedelta(days=days)
    G, T = Grievance, DepartmentTask
    place = (G.domain == domain.name, G.taluka.in_(talukas), G.category_id.is_not(None))
    openly = (G.sensitive.is_(False), G.identity_hiding.is_(False))
    current = or_(G.submitted_at >= since, G.status != GrievanceStatus.CLOSED, G.closed_at >= since)
    known = or_(current, G.submitted_at >= now - timedelta(days=domain.hotspots.recurrence_window_days))
    columns = (G.id, G.category_id, G.department_id, G.status, G.priority, G.taluka, G.locality, G.lat, G.lon, G.incident_id, G.submitted_at, G.closed_at)
    every = session.exec(select(*columns).where(*place, *openly, known).order_by(G.submitted_at, G.id)).all()
    left_out = session.exec(select(func.count()).select_from(G).where(*place, current, or_(G.sensitive.is_(True), G.identity_hiding.is_(True)))).one()
    cases = {g.id: g for g in every if aware(g.submitted_at) >= since or g.status != GrievanceStatus.CLOSED or (g.closed_at and aware(g.closed_at) >= since)}

    mine = select(G.id).where(*place, *openly, current)
    all_tasks = session.exec(select(T.id, T.grievance_id, T.category_id, T.department_id, T.officer_id, T.kind, T.mandatory, T.status, T.created_at, T.completed_at, T.due_at)
                             .where(T.grievance_id.in_(mine)).order_by(T.grievance_id, T.number)).all()
    tasks = {t.id: t for t in all_tasks if t.mandatory and (t.status != TaskStatus.COMPLETED or aware(t.completed_at or t.created_at) >= since)}
    orders = session.exec(select(TaskDependency.task_id, TaskDependency.prerequisite_id).where(TaskDependency.grievance_id.in_(mine))).all()
    transfers = [x for x in session.exec(select(TaskTransfer.id, TaskTransfer.task_id, TaskTransfer.grievance_id, TaskTransfer.from_department_id, TaskTransfer.to_department_id,
                                                TaskTransfer.at).where(TaskTransfer.grievance_id.in_(mine), TaskTransfer.outcome.in_(("moved", "decided")), TaskTransfer.at >= since))
                 if x.from_department_id != x.to_department_id]
    task_at = {i: aware(at) for i, at in session.exec(select(TaskEvent.task_id, func.max(TaskEvent.at)).where(TaskEvent.grievance_id.in_(mine)).group_by(TaskEvent.task_id))}
    repairs = defaultdict(list)
    for gid, at in session.exec(select(ClosureReport.grievance_id, ClosureReport.created_at).join(G, G.id == ClosureReport.grievance_id).where(*place, *openly, known)):
        repairs[gid].append(aware(at))

    incidents = _incidents(list(cases.values()), domain)
    done = {t.id for t in all_tasks if t.status == TaskStatus.COMPLETED}
    dependencies = [(tasks[a], tasks[b]) for a, b in orders if a in tasks and b in tasks]
    data = Data(since, cases, incidents, tasks, dependencies, transfers, task_at, {}, {}, _hotspots(every, repairs, domain, now), left_out, None)
    at_of = lambda t: task_at.get(t.id) or aware(t.created_at)  # noqa: E731

    links: dict[str, Link] = {}

    def link(kind: str, a: str, b: str) -> Link:
        a, b = sorted((a, b))
        x = Link(kind, a, b)
        return links.setdefault(x.id, x)

    for t, before in dependencies:
        if t.department_id != before.department_id:
            waiting = before.id not in done
            x = link("dependency", t.department_id, before.department_id)
            x.add((t.id, before.id), max(at_of(t), at_of(before)), [t.grievance_id], 1.0 if waiting else cfg.resolved_weight, (t.department_id, before.department_id))
            x.open += waiting
    by_case: dict[str, list] = defaultdict(list)
    for t in tasks.values():
        by_case[t.grievance_id].append(t)
        case = cases[t.grievance_id]
        if t.kind and case.department_id and t.department_id != case.department_id:  # an inspection for another department
            link("resource", t.department_id, case.department_id).add(t.id, at_of(t), [case.id], 1.0, (t.department_id, case.department_id))
    where = {g.id: n for n, cl in enumerate(incidents) for g in cl}
    for gid, ts in by_case.items():
        work = [t for t in ts if t.kind is None]
        for a, b in combinations(sorted({t.department_id for t in work}), 2):
            x = link("joint", a, b)
            x.add(where[gid], max(map(at_of, work)), [gid], departments={t.department_id for t in work})
            x.open += any(t.status != TaskStatus.COMPLETED for t in work if t.department_id in (a, b))
    for t in transfers:
        link("handoff", t.from_department_id, t.to_department_id).add(t.id, t.at, [t.grievance_id], 1.0, (t.from_department_id, t.to_department_id))
    _shared(incidents, domain, link)
    _infrastructure(session, domain, talukas, link)
    _inspections(session, domain, cases, since, link)
    _history(session, domain, talukas, now, link)

    enough = {"handoff": cfg.min_handoffs, "history": cfg.min_history}
    data.links = {k: x for k, x in sorted(links.items()) if len(x.units) >= enough.get(x.type, 1)
                  and (x.type != "shared" or x.confirmed or len(x.units) >= cfg.min_shared)}
    data.departments = _departments(data, domain)
    times = [aware(g.submitted_at) for g in cases.values()] + list(task_at.values()) + [aware(g.closed_at) for g in cases.values() if g.closed_at] + [aware(t.at) for t in transfers]
    data.updated_at = max(times, default=None)
    return data


def _incidents(rows: list, domain: DomainConfig) -> list[list]:
    """Separate incidents: Extension 06's grouping, and cases that a person linked are one incident whatever their kind."""
    groups = defaultdict(list)
    for g in rows:
        groups[g.category_id, g.taluka].append(g)
    clusters = [cl for _, part in sorted(groups.items()) for cl in hs.cluster_incidents(part, domain.hotspots)]
    out, by_person = [], {}
    for cl in clusters:
        named = {g.incident_id for g in cl if g.incident_id}
        old = next((by_person[i] for i in sorted(named) if i in by_person), None)
        if old is None:
            old = []
            out.append(old)
        old.extend(cl)
        by_person.update(dict.fromkeys(named, old))
    return out


def _shared(incidents: list[list], domain: DomainConfig, link) -> None:
    """One problem that concerns two departments: linked by a person, or separate damages at one spot at about the same
    time. The second is an estimate from place and time, only for work on things that stand there (tasks.work)."""
    cfg = domain.taluka_map
    spots = defaultdict(list)
    for n, cl in enumerate(incidents):
        last = max(aware(g.submitted_at) for g in cl)
        for a, b in combinations(sorted({g.department_id for g in cl if g.department_id}), 2):
            x = link("shared", a, b)
            x.add(("incident", n), last, [g.id for g in cl], departments={g.department_id for g in cl if g.department_id})
            x.confirmed += 1
        first = min(cl, key=lambda g: (aware(g.submitted_at), g.id))
        if first.department_id and first.category_id in domain.tasks.work:
            spots[first.taluka].append((aware(first.submitted_at), n, first, cl))
    pairs = defaultdict(list)
    for there in spots.values():
        there.sort(key=lambda s: s[:2])
        for i, (at, n, g, cl) in enumerate(there):
            for at2, m, h, other in there[i + 1:]:
                if at2 - at > timedelta(days=cfg.shared_days):
                    break
                if g.department_id == h.department_id:
                    continue
                d = hs._dist_km(g, h)
                if d <= domain.hotspots.dedup_distance_km if d is not None else bool(g.locality) and g.locality == h.locality:
                    pairs[tuple(sorted((g.department_id, h.department_id)))].append((n, m, at2, cl + other))
    for (a, b), found in pairs.items():
        used: set[int] = set()
        for n, m, at, cl in found:  # an incident stands for one shared problem, not for one per neighbour
            if n not in used and m not in used:
                used |= {n, m}
                link("shared", a, b).add(("spot", n, m), at, [g.id for g in cl])


def _caretaker(domain: DomainConfig, asset) -> str | None:
    cat = domain.rule(domain.taluka_map.asset_work.get(asset.kind), asset.taluka)
    return cat.responsible_department_id if cat else None


def _infrastructure(session: Session, domain: DomainConfig, talukas, link) -> None:
    assets = {a.id: a for a in session.exec(select(InfrastructureAsset.id, InfrastructureAsset.kind, InfrastructureAsset.name, InfrastructureAsset.taluka)
                                            .where(InfrastructureAsset.domain == domain.name, InfrastructureAsset.taluka.in_(talukas)))}
    A = AssetConnection
    for c in session.exec(select(A.from_asset_id, A.to_asset_id, A.relation, A.created_at).where(A.verified.is_(True))):
        one, two = assets.get(c.from_asset_id), assets.get(c.to_asset_id)
        a, b = (_caretaker(domain, x) if x else None for x in (one, two))
        if a and b and a != b:
            x = link("resource", a, b)
            x.add(("asset", c.from_asset_id, c.to_asset_id), c.created_at)
            x.confirmed += 1
            x.assets |= {i.id: {"asset_id": i.id, "name": i.name, "kind": i.kind, "department_id": d, "relation": c.relation} for i, d in ((one, a), (two, b))}


def _inspections(session: Session, domain: DomainConfig, cases: dict, since: datetime, link) -> None:
    """A preventive inspection one department was asked for because of cases of another."""
    R = InspectionRecommendation
    for i, dep, status, ids, at in session.exec(select(R.id, R.department_id, R.status, R.supporting_grievance_ids_json, R.created_at).where(R.domain == domain.name, R.created_at >= since)):
        if status != "approved":
            continue
        theirs = [cases[g] for g in json.loads(ids) if g in cases]
        for other in {g.department_id for g in theirs} - {dep, None}:
            link("resource", dep, other).add(("inspection", i), at, [g.id for g in theirs if g.department_id == other], 1.0, (dep, other))


def _history(session: Session, domain: DomainConfig, talukas, now: datetime, link) -> None:
    """Closed cases of the past: work that normally follows other work (tasks.work.after) at the same place soon after it.
    Only a possible relationship, never a dependency, and it does not count for the score."""
    H, cfg = HistoricalCase, domain.taluka_map
    kinds = {k: w.after for k, w in domain.tasks.work.items() if w.after}
    wanted = set(kinds) | {a for after in kinds.values() for a in after}
    spots = defaultdict(list)
    for r in session.exec(select(H.grievance_id, H.category_id, H.broad_location_taluka, H.broad_location_locality, H.submission_date).where(
            H.category_id.in_(wanted), H.broad_location_taluka.in_(talukas), H.sensitive.is_(False), H.identity_hiding.is_(False), H.submission_date <= now.date())):
        spots[r.broad_location_taluka, r.broad_location_locality].append(r)
    for there in spots.values():
        for later in there:
            for first in there:
                if first.category_id not in kinds.get(later.category_id, ()) or abs((later.submission_date - first.submission_date).days) > cfg.history_days:
                    continue
                a, b = (domain.rule(r.category_id, r.broad_location_taluka).responsible_department_id for r in (later, first))
                if a != b:
                    x = link("history", a, b)
                    x.add((later.grievance_id, first.grievance_id), None, direction=(a, b))
                    x.past.append({"taluka": later.broad_location_taluka, "locality": later.broad_location_locality,
                                   "categories": [later.category_id, first.category_id], "dates": [later.submission_date, first.submission_date]})


def _hotspots(rows: list, repairs: dict, domain: DomainConfig, now: datetime) -> list[dict]:
    """The recurring places of Extension 06, by its own rules, without its blast radius."""
    since, groups = now - timedelta(days=domain.hotspots.recurrence_window_days), defaultdict(list)
    for g in rows:
        if aware(g.submitted_at) >= since:
            groups[g.category_id, g.taluka or "UNKNOWN", g.locality or g.taluka or "UNKNOWN"].append(g)
    out = []
    for (cat, taluka, locality), part in sorted(groups.items()):
        clusters = hs.cluster_incidents(part, domain.hotspots)
        if len(clusters) > 1:
            kind = hs.classify(clusters, sorted(at for g in part for at in repairs.get(g.id, ())), domain.hotspots)
            out.append({"hotspot_id": hs.hotspot_id(cat, taluka, locality), "category_id": cat, "taluka": taluka, "locality": locality, "classification": kind,
                        "incidents": len(clusters), "reports": len(part), "departments": sorted({g.department_id for g in part if g.department_id}),
                        "last_at": max(aware(g.submitted_at) for g in part)})
    return sorted(out, key=lambda h: (h["classification"] != "recurring", -h["incidents"], h["hotspot_id"]))


def _departments(data: Data, domain: DomainConfig) -> dict[str, dict]:
    cfg = domain.taluka_map
    work = defaultdict(list)
    for t in data.tasks.values():
        if t.kind is None:
            work[t.department_id].append(t)
    planned = {(t.grievance_id, t.department_id) for ts in work.values() for t in ts}
    helpers = defaultdict(set)
    for gid, dep in planned:
        helpers[gid].add(dep)
    of = defaultdict(list)  # department -> its incidents
    for cl in data.incidents:
        for dep in {g.department_id for g in cl if g.department_id} | {d for g in cl for d in helpers[g.id]}:
            of[dep].append(cl)
    tied: dict[str, dict[str, float]] = defaultdict(dict)  # department -> task -> weight of its strongest dependency
    for x in data.links.values():
        if x.type == "dependency":
            for (t, before), w in x.units.items():
                for i in (t, before):
                    d = data.tasks[i].department_id
                    tied[d][i] = max(w, tied[d].get(i, 0))
    handed = defaultdict(set)
    for t in data.transfers:
        handed[t.from_department_id].add(t.task_id)
        handed[t.to_department_id].add(t.task_id)
    # What counts as shared is what the map shows: too few spots for a link are no shared problem yet.
    sharing = defaultdict(set)
    for x in data.links.values():
        if x.type == "shared":
            for d in (x.a, x.b):
                sharing[d] |= x.cases
    out = {}
    for d in domain.departments.values():
        dep, mine = d.department_id, of[d.department_id]
        ids = {t.id for t in work[dep]} | handed[dep]
        own_work = len(ids) + sum(not any((g.id, dep) in planned for g in cl) for cl in mine)
        with_others = sum(any(helpers[g.id] - {dep} or (helpers[g.id] and g.department_id != dep) for g in cl) for cl in mine)
        counts = {
            "involvement": (with_others, len(mine)),
            "shared": (sum(any(g.id in sharing[dep] for g in cl) for cl in mine), len(mine)),
            "dependency": (sum(tied[dep].values()), own_work),
            "handoff": (len(handed[dep]), own_work),
        }
        factors = {k: {"count": round(n, 1), "of": base, "points": round(100 * min(1.0, n / base / cfg.full_share), 1) if base else 0.0} for k, (n, base) in counts.items()}
        enough = len(mine) >= cfg.min_incidents
        score = round(sum(getattr(cfg.weights, k) * f["points"] for k, f in factors.items()), 1) if enough else None
        cases = [g for g in data.cases.values() if g.department_id == dep]
        out[dep] = {"department_id": dep, "name": d.department_name, "score": score, "orbit": "inner" if (score or 0) >= cfg.inner else "middle" if (score or 0) >= cfg.middle else "outer",
                    "enough_data": enough, "incidents": len(mine), "needed": cfg.min_incidents, "work": own_work, "factors": factors,
                    "active_cases": sum(g.status != GrievanceStatus.CLOSED for g in cases), "pending_tasks": sum(t.status != TaskStatus.COMPLETED for t in work[dep])}
    return out


# ---------------------------------------------------------------- what the Taluka Head reads

def link_view(x: Link, data: Data) -> dict:
    base = min(data.departments[d]["work" if x.type in ("dependency", "handoff") else "incidents"] for d in (x.a, x.b) if d in data.departments) if x.type != "history" else 0
    enough = all(data.departments[d]["enough_data"] for d in (x.a, x.b) if d in data.departments)
    weight = round(sum(x.units.values()), 1)
    top = x.directions.most_common()
    return {"id": x.id, "type": x.type, "style": STYLE[x.type], "a": x.a, "b": x.b, "departments": sorted(x.departments), "count": len(x.units), "weight": weight,
            "strength": round(100 * min(1.0, weight / base), 1) if enough and base else None, "open": x.open, "confirmed": x.confirmed,
            "from": top[0][0][0] if top else None, "to": top[0][0][1] if top else None, "both_ways": len(top) > 1, "last_at": x.last_at}


def overview(data: Data, domain: DomainConfig) -> dict:
    cfg = domain.taluka_map
    return {"departments": list(data.departments.values()), "links": [link_view(x, data) for x in data.links.values()], "left_out": data.left_out, "since": data.since,
            "updated_at": data.updated_at, "weights": cfg.weights.model_dump(), "limits": {"inner": cfg.inner, "middle": cfg.middle}, "full_share": cfg.full_share,
            "min_incidents": cfg.min_incidents, "label": "recommendation"}


def _category(domain: DomainConfig, cid: str | None) -> str | None:
    c = domain.categories.get(cid or "")
    return f"{c.category} / {c.subcategory}" if c else cid


def _case_rows(data: Data, domain: DomainConfig, ids) -> list[dict]:
    """References only: no words of a citizen, no coordinates."""
    helpers = defaultdict(set)
    for t in data.tasks.values():
        helpers[t.grievance_id].add(t.department_id)
    rows = [data.cases[i] for i in ids if i in data.cases]
    rows.sort(key=lambda g: (g.status == GrievanceStatus.CLOSED, -aware(g.submitted_at).timestamp(), g.id))
    return [{"grievance_id": g.id, "category": _category(domain, g.category_id), "status": g.status, "priority": g.priority, "taluka": g.taluka, "locality": g.locality,
             "submitted_at": g.submitted_at, "departments": sorted(helpers[g.id] | ({g.department_id} if g.department_id else set()))} for g in rows[:SHOWN]]


def _task_rows(data: Data, domain: DomainConfig, tasks) -> list[dict]:
    before = defaultdict(list)
    for t, p in data.dependencies:
        if p.status != TaskStatus.COMPLETED:
            before[t.id].append(p.id)
    rows = sorted(tasks, key=lambda t: (t.status == TaskStatus.COMPLETED, aware(t.due_at), t.id))
    return [{"task_id": t.id, "grievance_id": t.grievance_id, "department_id": t.department_id, "work": _category(domain, t.category_id), "kind": t.kind, "status": t.status,
             "due_at": t.due_at, "waits_for": sorted(before[t.id])} for t in rows[:SHOWN]]


def _why(x: Link, v: dict, domain: DomainConfig) -> str:
    n, name = v["count"], lambda d: domain.departments[d].department_name if d in domain.departments else d
    a, b, many = name(x.a), name(x.b), "" if v["count"] == 1 else "s"
    others = [name(d) for d in v["departments"] if d not in (x.a, x.b)]
    if x.type == "dependency":
        text = f"{name(v['from'])} can start only when {name(v['to'])} has finished: recorded in {n} pair{many} of tasks, {x.open} still waiting."
        return text + (" In other cases it is the other way round." if v["both_ways"] else "")
    if x.type == "joint":
        return f"{a} and {b} have tasks in the same {'case' if n == 1 else f'{n} cases'}." + (f" {', '.join(others)} worked on some of them too." if others else "")
    if x.type == "handoff":
        return f"Work went from one of the two departments to the other {n} times."
    if x.type == "shared":
        spots = n - x.confirmed
        parts = [f"{x.confirmed} incident{'' if x.confirmed == 1 else 's'} linked by a person"] if x.confirmed else []
        parts += [f"{spots} spot{'' if spots == 1 else 's'} where both had a problem within {domain.taluka_map.shared_days} days (an estimate from place and time)"] if spots else []
        return "The two departments share " + " and ".join(parts) + "."
    if x.type == "resource":
        parts = [f"{x.confirmed} verified connection{'' if x.confirmed == 1 else 's'} between infrastructure they look after"] if x.confirmed else []
        parts += [f"{n - x.confirmed} inspection{'' if n - x.confirmed == 1 else 's'} by one department for the other"] if n > x.confirmed else []
        return "Recorded: " + " and ".join(parts) + "."
    return (f"A potential relationship only: {n} times in the past, work of {name(v['from'])} was needed within {domain.taluka_map.history_days} days at the place where "
            f"{name(v['to'])} had a case, in kinds of work that normally follow each other. No current record confirms it, and it does not count for the score.")


def link_detail(data: Data, domain: DomainConfig, link_id: str) -> dict | None:
    x = data.links.get(link_id)
    if x is None:
        return None
    v = link_view(x, data)
    cases = [data.cases[i] for i in x.cases if i in data.cases]
    ids = {g.id for g in cases}
    tasks = [t for t in data.tasks.values() if t.grievance_id in ids and (t.kind is None or x.type == "resource") and t.department_id in x.departments]
    kinds = Counter(g.category_id for g in cases)
    for p in x.past:
        kinds.update(p["categories"])
    moves = defaultdict(list)
    for t in data.transfers:
        if {t.from_department_id, t.to_department_id} <= x.departments:
            moves[t.from_department_id, t.to_department_id].append(aware(t.at))
    waiting = [(t, p) for t, p in data.dependencies if p.status != TaskStatus.COMPLETED and t.department_id != p.department_id and {t.department_id, p.department_id} <= x.departments]

    def part(d: str) -> str:
        did = Counter(t.department_id for t in tasks)[d]
        had = sum(g.department_id == d for g in cases)
        care = sum(a["department_id"] == d for a in x.assets.values())
        said = [f"{had} case{'' if had == 1 else 's'}" if had else "", f"{did} task{'' if did == 1 else 's'}" if did else "",
                f"looks after {care} connected asset{'' if care == 1 else 's'}" if care else ""]
        return ", ".join(filter(None, said)) or ("similar work in the past" if x.type == "history" else "took part in hand-offs")

    return {**v, "why": _why(x, v, domain), "departments": [{"department_id": d, "name": domain.departments[d].department_name if d in domain.departments else d, "part": part(d)}
                                                            for d in sorted(x.departments, key=lambda d: (d not in (x.a, x.b), d))],
            "categories": [{"category_id": c, "name": _category(domain, c), "count": n} for c, n in kinds.most_common()],
            "reports": len(cases), "incidents": len({n for n, cl in enumerate(data.incidents) if any(g.id in ids for g in cl)}) if x.type != "shared" else v["count"],
            "solved": sum(g.status == GrievanceStatus.CLOSED for g in cases), "cases": _case_rows(data, domain, x.cases), "tasks": _task_rows(data, domain, tasks),
            "unresolved": [{"task_id": t.id, "waits_for": p.id, "grievance_id": t.grievance_id, "from": t.department_id, "to": p.department_id} for t, p in waiting][:SHOWN],
            "handoffs": [{"from": a, "to": b, "count": len(at), "last_at": max(at)} for (a, b), at in sorted(moves.items())],
            "assets": sorted(x.assets.values(), key=lambda a: a["name"]), "past": x.past[:SHOWN], "enough_data": v["strength"] is not None, "label": "recommendation"}


def department_detail(data: Data, domain: DomainConfig, dep: str) -> dict | None:
    node = data.departments.get(dep)
    if node is None:
        return None
    name = lambda d: domain.departments[d].department_name if d in domain.departments else d  # noqa: E731
    links = [{**link_view(x, data), "other": x.b if x.a == dep else x.a, "other_name": name(x.b if x.a == dep else x.a)} for x in data.links.values() if dep in (x.a, x.b)]
    links.sort(key=lambda v: (v["type"] == "history", -(v["strength"] or 0), -v["weight"], v["id"]))
    needs, needed = Counter(), Counter()
    for t, p in data.dependencies:
        if t.department_id == dep != p.department_id:
            needs[p.department_id] += 1
        elif p.department_id == dep != t.department_id:
            needed[t.department_id] += 1
    mine = {g.id for g in data.cases.values() if g.department_id == dep}
    shared_cases = {t.grievance_id for t in data.tasks.values() if t.department_id != dep}
    pending = [t for t in data.tasks.values() if t.department_id == dep and t.status != TaskStatus.COMPLETED and (t.grievance_id in shared_cases or t.grievance_id not in mine)]
    recent = [{"grievance_id": t.grievance_id, "task_id": t.id, "status": t.status, "at": data.task_at.get(t.id) or aware(t.created_at)} for t in data.tasks.values() if t.department_id == dep]
    recent += [{"grievance_id": g, "task_id": None, "status": data.cases[g].status, "at": aware(data.cases[g].closed_at or data.cases[g].submitted_at)} for g in mine]
    counted = lambda c: [{"department_id": d, "name": name(d), "count": n} for d, n in c.most_common()]  # noqa: E731
    return {**node, "links": links, "depends_on": counted(needs), "depended_on_by": counted(needed), "pending_tasks": _task_rows(data, domain, pending),
            "cases": _case_rows(data, domain, [g for g in mine if data.cases[g].status != GrievanceStatus.CLOSED]),
            "hotspots": [{**h, "category": _category(domain, h["category_id"])} for h in data.hotspots if dep in h["departments"]][:SHOWN],
            "recent": sorted(recent, key=lambda r: (r["at"], r["grievance_id"]), reverse=True)[:8], "label": "recommendation"}
