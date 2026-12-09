"""Shared signal cache (plan Task 3.1): every FCAW signal of a case is computed once and reused by every function
that names it (severity and affected_citizens feed both priority and root_cause; workload feeds delay_risk; the
closure inputs feed closure_risk). A cache lives for one request or watchdog tick (`now` is fixed) and a case's
entry is rebuilt when its status history, officer, incident, priority or stored check results change.

Pipeline-time inputs that are not recomputable later are persisted on the grievance: `signals_json` (auditor
agreement, precedent agreement, precedents breached) and `closure_checks_json` (the latest ClosureChecks).
Signals with no evidence are reported in `missing` and dropped by the scorer (weights renormalised)."""
import json
import math
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, func, select

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import FCAWResult, score
from app.db.models import Grievance, GrievanceStatus, StatusEvent
from app.domain.models import DomainConfig

PAIRWISE = ("duplicate",)  # signals of a pair of cases: SignalCache.pair(a, b)
INTERNAL_SIGNALS = ("officer_reliability",)  # Task 3.5: internal scrutiny input, never shown (RULE-8)
RECURRENCE_DAYS = 90
RECURRENCE_SATURATION = 10
OPEN = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def public_fcaw(fcaw: FCAWResult) -> dict:
    """An FCAW result as shown to people, the ledger and traces: internal signals withheld (score and tier still
    include them)."""
    d = fcaw.model_dump()
    hidden = [k for k in INTERNAL_SIGNALS if k in d["weights"]]
    for key in ("signals", "weights", "contributions"):
        d[key] = {k: v for k, v in d[key].items() if k not in INTERNAL_SIGNALS}
    if hidden:
        d["explanation"] = f"{fcaw.function} (recommendation); internal scrutiny signals withheld"
    d["withheld_signals"] = len(hidden)
    return d


class CaseSignals:
    def __init__(self, grievance_id: str, version: tuple, groups: dict[str, tuple[tuple[str, ...], Callable]]):
        self.grievance_id, self.version = grievance_id, version
        self._groups = groups
        self._owner = {name: g for g, (names, _) in groups.items() for name in names}
        self.values: dict[str, float] = {}
        self.missing: set[str] = set()
        self.compute_count: Counter = Counter()
        self._done: set[str] = set()

    def get(self, name: str) -> float | None:
        group = self._owner.get(name)
        if group is None:
            self.missing.add(name)
            return None
        if group not in self._done:
            names, compute = self._groups[group]
            values, missing = compute()
            for n in names:
                self.compute_count[n] += 1
                if n in missing or n not in values:
                    self.missing.add(n)
                else:
                    self.values[n] = float(min(1.0, max(0.0, values[n])))
            self._done.add(group)
        return self.values.get(name)

    def vector(self, profile: Profile) -> tuple[dict[str, float], list[str]]:
        vals = {n: self.get(n) for n in profile.weights}
        return {n: (v if v is not None else 0.0) for n, v in vals.items()}, [n for n, v in vals.items() if v is None]


class SignalCache:
    def __init__(self, session: Session, domain: DomainConfig, profiles: dict[str, Profile], tiers: Tiers, *,
                 delay_model=None, embedder=None, now: datetime | None = None):
        self.session, self.domain, self.profiles, self.tiers = session, domain, profiles, tiers
        self.delay_model, self.embedder = delay_model, embedder
        self.now = _aware(now or datetime.now(timezone.utc))
        self._cases: dict[str, CaseSignals] = {}
        self._pairs: dict[tuple[str, str], dict[str, float]] = {}

    # ------------------------------------------------------------ cases

    def _grievance(self, gid: str) -> Grievance:
        g = self.session.get(Grievance, gid)
        if g is None:
            raise KeyError(gid)
        return g

    def _version(self, g: Grievance) -> tuple:
        last = self.session.exec(select(func.max(StatusEvent.id)).where(StatusEvent.grievance_id == g.id)).one()
        return (last, str(g.status), g.officer_id, g.incident_id, g.priority, g.closure_checks_json, g.signals_json)

    def for_case(self, gid: str) -> CaseSignals:
        g = self._grievance(gid)
        version = self._version(g)
        cached = self._cases.get(gid)
        if cached is not None and cached.version == version:
            return cached
        case = CaseSignals(gid, version, self._groups(g))
        self._cases[gid] = case
        return case

    def _groups(self, g: Grievance) -> dict:
        return {
            "priority": (("severity", "affected_citizens", "vulnerable_site", "days_open"), lambda: self._priority(g)),
            "delay": (("dept_delay_history", "current_workload", "complexity", "sla_remaining", "similar_cases"),
                      lambda: self._delay(g)),
            "closure": (("evidence_match", "citizen_signal", "geo_time_consistency", "officer_reliability",
                         "closure_speed_vs_norm"), lambda: self._closure(g)),
            "routing": (("classifier_conf", "auditor_agreement", "precedent_agreement"), lambda: self._routing(g)),
            "root": (("recurrence", "departments_involved"), lambda: self._root(g)),
        }

    def _stored(self, g: Grievance) -> dict:
        try:
            return json.loads(g.signals_json or "{}")
        except ValueError:
            return {}

    def _days_open(self, g: Grievance) -> float:
        start = g.sla_started_at or g.submitted_at
        return max(0.0, (self.now - _aware(start)).total_seconds() / 86400)

    def _priority(self, g: Grievance):
        from app.core.models.duplicates import distinct_citizens
        from app.core.routing import RouteInput, priority_signals

        cat = self.domain.categories.get(g.category_id) if g.category_id else None
        if cat is None:
            return {}, {"severity", "affected_citizens", "vulnerable_site", "days_open"}
        return priority_signals(RouteInput(category=cat, taluka=g.taluka, description=g.description_redacted,
                                           urgency=g.urgency, distinct_citizens=distinct_citizens(self.session, g, self.domain),
                                           days_open=self._days_open(g), now=self.now), self.domain), set()

    def _delay(self, g: Grievance):
        from app.core.models.delay import delay_risk_signals

        names = {"dept_delay_history", "current_workload", "complexity", "sla_remaining", "similar_cases"}
        cat = self.domain.categories.get(g.category_id) if g.category_id else None
        if cat is None or self.delay_model is None:
            return {}, names
        officer = self.domain.officers.get(g.officer_id) if g.officer_id else None
        load = None
        if officer:
            n = self.session.exec(select(func.count()).select_from(Grievance).where(
                Grievance.officer_id == officer.officer_id, Grievance.status.in_(OPEN))).one()
            load = (n, officer.max_load)
        breached = self._stored(g).get("precedents_breached")
        sig = delay_risk_signals(self.delay_model, cat, load, self._days_open(g), tuple(breached) if breached else None)
        missing = {n for n, absent in (("current_workload", load is None), ("similar_cases", not breached)) if absent}
        return sig, missing

    def _closure(self, g: Grievance):
        from app.core.models.closure import ClosureChecks, citizen_signal, closure_signals
        from app.core.models.reliability import reliability_for_closure

        names = {"evidence_match", "citizen_signal", "geo_time_consistency", "officer_reliability",
                 "closure_speed_vs_norm"}
        if not g.closure_checks_json or not g.officer_id:
            return {}, names
        checks = ClosureChecks(**json.loads(g.closure_checks_json))
        medians = dict(self.delay_model.category_median) if self.delay_model is not None else {}
        rel = reliability_for_closure(self.session, self.domain, g.officer_id, medians)
        return closure_signals(checks, rel, citizen_signal(self.session, g, self.domain.closure),
                               self.domain.closure), set()

    def _routing(self, g: Grievance):
        stored = self._stored(g).get("routing_confidence") or {}
        values = dict(stored)
        if g.intake_confidence is not None:
            values.setdefault("classifier_conf", g.intake_confidence)
        names = {"classifier_conf", "auditor_agreement", "precedent_agreement"}
        return values, names - set(values)

    def _root(self, g: Grievance):
        since = self.now - timedelta(days=RECURRENCE_DAYS)
        n = self.session.exec(select(func.count()).select_from(Grievance).where(
            Grievance.category_id == g.category_id, Grievance.taluka == g.taluka, Grievance.id != g.id,
            Grievance.submitted_at >= since)).one()
        recurrence = min(1.0, math.log1p(n) / math.log1p(RECURRENCE_SATURATION))
        depts = {g.department_id}
        if g.incident_id:
            depts |= set(self.session.exec(select(Grievance.department_id).where(
                Grievance.incident_id == g.incident_id)).all())
        depts.discard(None)
        return {"recurrence": recurrence, "departments_involved": min(1.0, max(0, len(depts) - 1) / 2)}, set()

    # ------------------------------------------------------------ scoring

    def score_case(self, function: str, gid: str, overrides: list[str] | None = None) -> FCAWResult | None:
        """FCAW result for one case, or None when no signal of the function has evidence (e.g. no closure yet)."""
        if function in PAIRWISE:
            raise ValueError(f"{function} scores a pair: use pair()")
        profile = self.profiles[function]
        signals, missing = self.for_case(gid).vector(profile)
        if len(missing) == len(profile.weights):
            return None
        return score(function, signals, self.profiles, self.tiers, overrides=overrides, missing=missing)

    def public(self, function: str, gid: str) -> dict | None:
        res = self.score_case(function, gid)
        return None if res is None else public_fcaw(res)

    def pair(self, a: str, b: str) -> dict[str, float]:
        from app.core.models.duplicates import geo_signal, semantic_signal, time_signal

        key = tuple(sorted((a, b)))
        if key not in self._pairs:
            ga, gb = self._grievance(a), self._grievance(b)
            if self.embedder is None:
                from app.core.models.embeddings import HashEmbedder

                self.embedder = HashEmbedder()
            cat = self.domain.categories.get(ga.category_id) if ga.category_id else None
            self._pairs[key] = {"semantic": semantic_signal(ga, gb, self.embedder), "geo": geo_signal(ga, gb),
                                "time": time_signal(ga, gb, cat.sla_days if cat else 1)}
        return self._pairs[key]
