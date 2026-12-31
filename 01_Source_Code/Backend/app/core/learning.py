"""What the supervisor's decisions teach. A decision counts as an earlier case for the ranking once the department it chose
has accepted the case and still has it. Equal corrections that repeat become proposals for a person to read: nothing here
changes a category, a weight or a rule. That is done with a policy update (Extension 01) or in the configuration."""
import json
import logging
from collections import defaultdict
from datetime import datetime
from types import SimpleNamespace

from sqlmodel import Session, select

from app.db.models import Grievance, RoutingDecision
from app.domain.models import DomainConfig

log = logging.getLogger(__name__)
NEWEST = 200  # decisions compared with a new complaint
_vectors: dict[tuple, object] = {}  # of texts compared before, for the running server


def keep(session: Session, domain: DomainConfig, g: Grievance, by: str, now: datetime, *, cause: str | None, predictions: list[dict], secondary: list[dict],
         assessments: list[dict], reason: str, feedback: str | None, fits: bool, new_kind: str | None) -> RoutingDecision:
    row = RoutingDecision(grievance_id=g.id, by=by, at=now, cause=cause, predictions_json=json.dumps(predictions), category_id=g.category_id, department_id=g.department_id,
                          secondary_json=json.dumps(secondary), assessments_json=json.dumps(assessments), differs=differs(domain, predictions, g.department_id, g.category_id), reason=reason,
                          feedback=feedback, fits=fits, new_kind=new_kind, weights_version=domain.assignment.version)
    session.add(row)
    return row


def differs(domain: DomainConfig, predictions: list[dict], department_id: str, category_id: str | None) -> bool:
    """From a recommendation, not from a weak guess below the minimum score."""
    return bool(predictions) and predictions[0]["score"] >= domain.assignment.min_score and (predictions[0]["department_id"], predictions[0]["category_id"]) != (department_id, category_id)


def _text(g: Grievance) -> str:
    return g.english_text or g.description_redacted


def precedents(session: Session, memory, g: Grievance) -> list:
    """Approved decisions that are similar to this complaint; those about confidential cases are never compared."""
    if memory is None:
        return []
    rows = session.exec(select(RoutingDecision, Grievance).join(Grievance, Grievance.id == RoutingDecision.grievance_id).where(
        Grievance.domain == g.domain, Grievance.id != g.id, Grievance.accepted_at.is_not(None), Grievance.department_id == RoutingDecision.department_id,
        Grievance.category_id == RoutingDecision.category_id, Grievance.sensitive.is_(False), Grievance.identity_hiding.is_(False)).order_by(RoutingDecision.id.desc()).limit(NEWEST)).all()
    if not rows:
        return []
    try:
        new = [(d, c) for d, c in rows if (id(memory), d.id, _text(c)) not in _vectors]
        if new:
            for (d, c), v in zip(new, memory.embedder.embed([_text(c) for _, c in new], "passage"), strict=True):
                _vectors[(id(memory), d.id, _text(c))] = v
        q = memory.embedder.embed([_text(g)], "query")[0]
    except Exception as e:  # the service that compares texts is down: the other signals have to do
        log.warning("earlier decisions could not be compared (%s)", type(e).__name__)
        return []
    return [SimpleNamespace(category_id=d.category_id, similarity=float(_vectors[(id(memory), d.id, _text(c))] @ q)) for d, c in rows]


def proposals(session: Session, domain: DomainConfig) -> list[dict]:
    """For the supervisor to read. Each one says what was corrected how often, and in which cases."""
    least = domain.assignment.proposal_from
    rows = session.exec(select(RoutingDecision).join(Grievance, Grievance.id == RoutingDecision.grievance_id).where(Grievance.domain == domain.name).order_by(RoutingDecision.id)).all()
    moved, new, shared = defaultdict(list), defaultdict(list), defaultdict(list)
    for d in rows:
        first = json.loads(d.predictions_json)[:1]
        if d.differs and first and first[0]["category_id"] != d.category_id:
            moved[(first[0]["category_id"], d.category_id)].append(d)
        if not d.fits and d.new_kind:
            new[d.new_kind.strip().casefold()].append(d)
        for s in json.loads(d.secondary_json):
            shared[(d.category_id, s["department_id"])].append(d)
    name = lambda c: f"{x.category} / {x.subcategory}" if (x := domain.categories.get(c)) else c  # noqa: E731
    dep = lambda d: domain.departments[d].department_name if d in domain.departments else d  # noqa: E731
    out = [{"kind": "routing_rule", "from": a, "to": b, "text": f"What the AI reads as {name(a)} was {name(b)} in {len(v)} cases. Look at the words and weights of both.", "cases": v}
           for (a, b), v in moved.items()]
    out += [{"kind": "new_category", "name": v[-1].new_kind.strip(), "department_id": v[-1].department_id,
             "text": f"No kind of problem fitted {len(v)} complaints; the supervisor called it {v[-1].new_kind.strip()}. A new kind may be needed at {dep(v[-1].department_id)}.", "cases": v}
            for v in new.values()]
    out += [{"kind": "shared_work", "category_id": c, "department_id": d, "text": f"{name(c)} needed {dep(d)} as well in {len(v)} cases.", "cases": v} for (c, d), v in shared.items()]
    return sorted(({**p, "count": len(p["cases"]), "cases": [x.grievance_id for x in p["cases"]][-10:], "label": "recommendation"} for p in out if len(p["cases"]) >= least),
                  key=lambda p: -p["count"])
