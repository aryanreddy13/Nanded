import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool, field_validator
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from app.agents.graph import run_pipeline
from app.agents.nodes.intake import DraftOut
from app.api.deps import build_deps
from app.api.deps import get_domain, get_session, get_settings_dep, not_implemented, require_user
from app.api.human import log_human, set_status
from app.core.fcaw.profiles import Tiers
from app.core.models.duplicates import fingerprint
from app.jobs.watchdog import BASE_FRACTIONS, checkpoints, reset_for_new_officer
from app.core.lifecycle import assignment_problem, can_transition, officer_of
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.notify.channels import Notifier
from app.core.policy.shield import apply_shield
from app.agents.logging import log_ai
from app.db.models import (
    Alert, CheckpointFired, Draft, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage, ReviewItem, StatusEvent,
    WatchdogState,
)
from app.domain.models import DomainConfig
from app.privacy.identity import hmac_identity, normalise_phone

router = APIRouter(prefix="/api/grievances", tags=["grievances"])


class SubmitIn(BaseModel):
    draft_id: str = Field(min_length=1)
    confirm: StrictBool
    phone: str | None = Field(default=None, max_length=20)
    allow_unverified_location: bool = False
    allow_human_review: bool = False

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if len(normalise_phone(v)) != 10:
            raise ValueError("phone must be a 10-digit Indian mobile number (optionally +91 or 0)")
        return v


def next_grievance_id(session: Session) -> str:
    ids = session.exec(select(Grievance.id).where(Grievance.id.like("NS-%"))).all()
    top = max((int(i[3:]) for i in ids if i[3:].isdigit()), default=0)
    return f"NS-{top + 1:06d}"


def is_hidden(g: Grievance) -> bool:
    """Sensitive cases, and cases nobody has categorised yet (could be sensitive), never show text."""
    return g.sensitive or g.category_id is None


@router.post("", status_code=201)
def submit(body: SubmitIn, request: Request, session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain), settings=Depends(get_settings_dep)) -> dict:
    if body.confirm is not True:
        raise HTTPException(400, "the citizen must confirm the draft (confirm: true)")
    row = session.get(Draft, body.draft_id)
    if row is None:
        raise HTTPException(404, "draft not found")
    if row.confirmed:
        raise HTTPException(409, {"detail": "draft already submitted", "grievance_id": row.grievance_id})
    draft = DraftOut(**json.loads(row.payload_json))
    unverified_loc = (
        not draft.ready_to_confirm
        and body.allow_unverified_location
        and draft.allow_unverified_location
        and not draft.location.taluka
    )
    human_review_fallback = (
        not draft.ready_to_confirm
        and body.allow_human_review
        and draft.allow_human_review_submit
    )
    unverified_submit = unverified_loc or human_review_fallback
    if not draft.ready_to_confirm and not unverified_submit:
        raise HTTPException(409, {"detail": "draft incomplete", "missing_details": draft.missing_details})

    now = datetime.now(timezone.utc)
    cat = domain.categories.get(draft.category_suggestion.category_id) if draft.category_suggestion else None
    shield = apply_shield(draft.raw_text, cat, domain) if cat else None
    citizen = hmac_identity(body.phone, settings.hmac_secret) if body.phone else None
    if (shield and shield.hide_identity) or cat is None:
        citizen = None  # identity hiding, or uncategorised (might be sensitive): store nothing linkable

    coord_dept = domain.coordination_department_id or (cat.responsible_department_id if cat else None)
    fields = dict(
        domain=domain.name,
        category_id=cat.category_id if cat else None,
        department_id=coord_dept if unverified_submit else (cat.responsible_department_id if cat else None),
        description=draft.raw_text,
        description_redacted=draft.description,
        summary_en=draft.summary_en or None,
        english_text=draft.english_text or None,
        sentiment=draft.sentiment,
        intake_confidence=draft.category_suggestion.confidence if draft.category_suggestion else None,
        language=draft.language,
        taluka=(draft.detected_place or "UNVERIFIED") if (unverified_submit and not draft.location.taluka) else draft.location.taluka,
        locality=draft.location.locality,
        location_status="UNVERIFIED" if (unverified_submit and not draft.location.taluka) else "VERIFIED",
        urgency=draft.urgency,
        priority=(cat.default_priority.value if cat else "MEDIUM"),
        status=GrievanceStatus.HUMAN_REVIEW if (unverified_submit or not cat) else GrievanceStatus.SUBMITTED,
        sensitive=bool(cat and cat.sensitive),
        identity_hiding=bool(cat is None or cat.identity_hiding),
        emergency=bool(draft.emergency),
        shield_token_hash=shield.token_hash if shield and shield.active else None,
        citizen_hmac=citizen,
        submitted_at=now,
        due_at=now + timedelta(days=cat.sla_days if cat else 1),
    )
    probe = Grievance(id="probe", **fields)
    fingerprint(probe, domain)
    fields.update(h3_cell=probe.h3_cell, same_issue_fp=probe.same_issue_fp, same_person_fp=probe.same_person_fp)
    existing = _open_resubmission(session, probe.same_person_fp)
    if existing is not None:  # same citizen, issue, place and window: reply with the existing ID, no new record
        row.confirmed = True
        row.grievance_id = existing.id
        session.add(row)
        deps = build_deps(request, session)
        log_ai(deps, tool="intake", record_id=existing.id, decision="RESUBMISSION_EXISTING", confidence=1.0,
               summary=f"same citizen re-reported {existing.category_id} in the same place and window; "
                       f"existing case returned, no new record", policy_rule=None)
        session.commit()
        return JSONResponse({"grievance_id": existing.id, "resubmission": True, "status": existing.status.value},
                            status_code=200)
    for attempt in range(5):  # IDs are sequential; retry if a concurrent submit took ours
        g = Grievance(id=next_grievance_id(session), **fields)
        session.add(g)
        session.add(StatusEvent(grievance_id=g.id, from_status=None, to_status=g.status, actor="CITIZEN",
                                note="citizen confirmed draft"))
        row.confirmed = True
        row.grievance_id = g.id
        session.add(row)
        try:
            session.commit()
            break
        except IntegrityError:
            session.rollback()
            row = session.get(Draft, body.draft_id)
            if attempt == 4:
                raise HTTPException(503, "could not allocate a grievance id, please retry")
    deps = build_deps(request, session)
    log_ai(deps, tool="intake", record_id=g.id,
           decision="CATEGORY_SUGGESTED" if cat else "UNCATEGORISED",
           confidence=g.intake_confidence or 0.0, model=getattr(deps.llm, "model", "unknown"),
           summary=(f"intake suggested {cat.category_id}, taluka {g.taluka}; citizen confirmed" if cat
                    else f"intake could not categorise ({draft.review_hint or 'unsure'}); taluka {g.taluka}"),
           policy_rule=None if cat else "RULE-12")
    if draft.emergency:
        session.add(Alert(kind="emergency", grievance_id=g.id, tier="Critical",
                          message="Emergency phrase detected - citizen shown 108/112"))
        log_ai(deps, tool="emergency_check", record_id=g.id, decision="EMERGENCY_BANNER_SHOWN", confidence=1.0,
               summary="emergency keywords detected; 108/112 guidance banner displayed to citizen",
               policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    if unverified_submit:
        session.add(ReviewItem(kind="supervisor", grievance_id=g.id, reason="outside configured jurisdiction",
                               payload_json=json.dumps({"detected_place": draft.detected_place})))
        log_ai(deps, tool="policy_guard", record_id=g.id, decision="FALLBACK_HUMAN", confidence=0.0,
               summary="outside configured jurisdiction; routed to coordination department for human review",
               policy_rule="OUT_OF_JURISDICTION")
        session.commit()
    else:
        try:
            run_pipeline(deps, g.id)
        except Exception as e:  # RULE-12: any pipeline failure ends in human review, never in a 500 or a stuck case
            session.rollback()
            g = session.get(Grievance, g.id)
            if g.status != GrievanceStatus.HUMAN_REVIEW:
                session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=GrievanceStatus.HUMAN_REVIEW,
                                        actor="AI_SYSTEM", note="pipeline error"))
                g.status = GrievanceStatus.HUMAN_REVIEW
            session.add(g)
            session.add(ReviewItem(kind="low_confidence", grievance_id=g.id, reason=f"AI pipeline error ({type(e).__name__})"))
            log_ai(deps, tool="pipeline", record_id=g.id, decision="FALLBACK_HUMAN", confidence=0.0,
                   summary=f"pipeline failed with {type(e).__name__}; human review", policy_rule="RULE-12")
            session.commit()
    session.refresh(g)
    dep = domain.departments.get(g.department_id) if g.department_id else None
    out = {
        "grievance_id": g.id,
        "status": g.status,
        "department": dep.department_name if dep else g.department_id,
        "eta_range": [
            g.eta_low.isoformat() if g.eta_low else g.submitted_at.date().isoformat(),
            g.eta_high.isoformat() if g.eta_high else g.due_at.date().isoformat(),
        ],
    }
    if shield and shield.active:
        out["case_token"] = shield.token  # returned exactly once
    return out


def _open_resubmission(session: Session, person_fp: str | None) -> Grievance | None:
    if not person_fp:
        return None
    return session.exec(select(Grievance).where(Grievance.same_person_fp == person_fp,
                                                Grievance.status != GrievanceStatus.CLOSED)
                        .order_by(Grievance.submitted_at)).first()


HIDDEN = "[SENSITIVE_CASE_TEXT_HIDDEN]"


def _load(session: Session, gid: str) -> Grievance:
    g = session.get(Grievance, gid)
    if g is None:
        raise HTTPException(404, "grievance not found")
    return g


def _plain_policy_summary(v: dict, g: Grievance) -> str:
    rule = v.get("policy_rule") or ""
    reason = v.get("policy_reason") or ""
    if g.sensitive or rule == "RULE-1":
        return "Held in Shield Mode: sensitive category requires human review"
    if rule == "OUT_OF_JURISDICTION":
        return "Needs human review: location is outside configured jurisdiction"
    if rule == "RULE-12":
        return "Needs human review: AI confidence below threshold or model unavailable"
    if "disagree" in reason.lower():
        return "Needs human review: AI checks disagree on routing"
    if g.status == GrievanceStatus.HUMAN_REVIEW:
        return "Needs human review: flagged by policy or audit check"
    if g.status in (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        return "Approved for automated routing"
    return reason or "Pending policy evaluation"


def _ai_view(session: Session, ids: set[str]) -> dict[str, dict]:
    """Latest auditor confidence and dispatch/policy summary per grievance, from the ledger."""
    view: dict[str, dict] = {}
    for e in session.exec(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(5000)):
        r = json.loads(e.record_json)
        gid = r.get("record_id")
        if gid not in ids or r.get("actor") != "AI_SYSTEM":
            continue
        v = view.setdefault(gid, {})
        if r["tool"] == "auditor" and "confidence" not in v:
            v["confidence"] = r["confidence"]
            v["audit_summary"] = r.get("reasoning_summary", "")
        if r["tool"] in ("dispatch", "policy_guard") and "policy_reason" not in v:
            v["policy_rule"] = r.get("policy_rule")
            v["policy_reason"] = f"{r.get('policy_rule') or ''} {r['reasoning_summary']}".strip()
    return view


_PRI_ORDER = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def _priority_floor_reason(g: Grievance, cat, tiers: Tiers) -> str | None:
    if cat is None or g.priority_score is None:
        return None
    tier_pri = tiers.tier(g.priority_score).upper()
    cat_pri = cat.default_priority.value
    if g.priority == cat_pri and _PRI_ORDER.index(tier_pri) < _PRI_ORDER.index(cat_pri):
        return f"level = category minimum {cat_pri}"
    return None


@router.get("")
def list_grievances(request: Request, status: GrievanceStatus | None = None, limit: int = 100,
                    session: Session = Depends(get_session),
                    domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    tiers = getattr(request.app.state, "tiers", None) or Tiers()
    q = select(Grievance).order_by(Grievance.emergency.desc(), Grievance.submitted_at.desc(), Grievance.id.desc()).limit(max(1, min(limit, 500)))
    if status:
        q = q.where(Grievance.status == status)
    rows = session.exec(q).all()
    ai = _ai_view(session, {g.id for g in rows})
    out = []
    for g in rows:
        v = ai.get(g.id, {})
        cat = domain.categories.get(g.category_id) if g.category_id else None
        dep = domain.departments.get(g.department_id) if g.department_id else None
        out.append({
            "grievance_id": g.id,
            "category_id": g.category_id,
            "category_name": f"{cat.category} / {cat.subcategory}" if cat else None,
            "department_id": g.department_id,
            "department_name": dep.department_name if dep else None,
            "officer_id": g.officer_id,
            "taluka": g.taluka,
            "priority": g.priority,
            "priority_score": g.priority_score,
            "priority_floor_reason": _priority_floor_reason(g, cat, tiers),
            "status": g.status,
            "summary_en": None if is_hidden(g) else g.summary_en,
            "sentiment": g.sentiment,
            "sensitive": g.sensitive,
            "emergency": g.emergency,
            "policy_reason": v.get("policy_reason"),
            "policy_summary": _plain_policy_summary(v, g),
            "policy_details": {
                "rule_id": v.get("policy_rule"),
                "audit_summary": v.get("audit_summary"),
                "raw_reason": v.get("policy_reason"),
                "confidence": v.get("confidence"),
            },
            "confidence": {"value": v.get("confidence"), "label": "recommendation"},
            "submitted_at": g.submitted_at,
            "due_at": g.due_at,
            "closed_at": g.closed_at,
        })
    return out


@router.get("/{gid}")
def get_grievance(gid: str, session: Session = Depends(get_session)) -> dict:
    from app.core.closure_flow import open_closure_items

    g = _load(session, gid)
    events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == gid).order_by(StatusEvent.id)).all()
    fired = {
        c.checkpoint: c.fired_at
        for c in session.exec(select(CheckpointFired).where(CheckpointFired.grievance_id == gid)).all()
    }
    cp_pct = {kind: int(frac * 100) for kind, frac in BASE_FRACTIONS}
    cp_label = {"remind": "50% Remind", "workload": "75% Workload check", "escalate": "Pre-breach (90%)"}
    cp_rows = [
        {
            "kind": cp.kind,
            "percent": cp_pct.get(cp.kind, 0),
            "label": cp_label.get(cp.kind, cp.kind),
            "due_at": cp.at,
            "fired_at": fired.get(cp.kind),
        }
        for cp in checkpoints(g.sla_started_at or g.submitted_at, g.due_at, g.p_miss)
    ]
    ws = session.get(WatchdogState, gid)
    outbox = session.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid).order_by(OutboxMessage.id)).all()
    alerts = session.exec(select(Alert).where(Alert.grievance_id == gid).order_by(Alert.id)).all()
    hidden = is_hidden(g)
    return {
        "grievance_id": g.id, "status": g.status, "category_id": g.category_id, "department_id": g.department_id,
        "officer_id": g.officer_id, "taluka": g.taluka, "locality": g.locality, "language": g.language,
        "description": HIDDEN if hidden else g.description_redacted,  # never the raw text
        "summary_en": None if hidden else g.summary_en, "sentiment": g.sentiment,
        "priority": g.priority,
        "priority_score": {"value": g.priority_score, "label": "recommendation"},
        "delay": {"p_miss": g.p_miss, "eta_low": g.eta_low, "eta_high": g.eta_high, "label": "recommendation"},
        "pending_closure_review": bool(open_closure_items(session, g)),
        "checkpoints": cp_rows,
        "reminders_sent": ws.reminders_sent if ws else 0,
        "notifications": [
            {
                "id": m.id, "channel": m.channel, "recipient_ref": m.recipient_ref, "template": m.template,
                "tier": m.tier, "body": HIDDEN if hidden else m.body_redacted, "at": m.created_at,
            }
            for m in outbox
        ],
        "alerts": [
            {
                "id": a.id, "kind": a.kind, "checkpoint": a.checkpoint, "tier": a.tier,
                "message": HIDDEN if hidden else a.message, "acknowledged_by": a.acknowledged_by, "at": a.created_at,
            }
            for a in alerts
        ],
        "incident_id": g.incident_id,
        "sensitive": g.sensitive, "submitted_at": g.submitted_at, "due_at": g.due_at,
        "history": [{"from": e.from_status, "to": e.to_status, "actor": e.actor, "at": e.at, "note": e.note} for e in events],
    }


class AssignIn(BaseModel):
    officer_id: str = Field(min_length=1)
    approved_by: str | None = None
    note: str | None = Field(default=None, max_length=500)


@router.patch("/{gid}/assign")
def assign(gid: str, body: AssignIn, user: str = Depends(require_user), session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain)) -> dict:
    g = _load(session, gid)
    cat = domain.categories.get(g.category_id) if g.category_id else None
    if cat is None:
        raise HTTPException(409, "set a category before assigning")
    problem = assignment_problem(officer_of(domain, body.officer_id), cat, g.taluka)
    if problem:
        raise HTTPException(400, problem)
    reassign = g.officer_id is not None and g.officer_id != body.officer_id
    if reassign:
        decision = evaluate(ProposedAction(kind=ActionKind.REASSIGN, actor="HUMAN", grievance_id=g.id,
                                           target_id=body.officer_id, approved_by=body.approved_by),
                            PolicyContext(category=cat, status=g.status,
                                          require_supervisor_for_reassign=domain.require_supervisor_for_reassign))
        if not decision.allowed:
            raise HTTPException(403, {"rule_id": decision.rule_id, "reason": decision.reason})
    if reassign:
        reset_for_new_officer(session, g)  # the new owner gets their own first reminder
    g.officer_id = body.officer_id
    g.department_id = cat.responsible_department_id
    if g.status in (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW, GrievanceStatus.REOPENED):
        set_status(session, g, GrievanceStatus.ASSIGNED, user, f"assigned to {body.officer_id}")
    session.add(g)
    note = f"to {body.officer_id}" + (f", approved by {body.approved_by}" if body.approved_by else "")
    log_human(session, user, "assign", g.id, "REASSIGN" if reassign else "ASSIGN", note)
    Notifier.mock(session).notify_assignment(g)
    session.commit()
    return {"grievance_id": g.id, "officer_id": g.officer_id, "status": g.status}


class StatusIn(BaseModel):
    status: GrievanceStatus  # REJECTED does not exist (RULE-3)
    note: str | None = Field(default=None, max_length=500)


@router.patch("/{gid}/status")
def change_status(gid: str, body: StatusIn, user: str = Depends(require_user), session: Session = Depends(get_session)) -> dict:
    g = _load(session, gid)
    if not can_transition(g.status, body.status):
        raise HTTPException(409, f"illegal transition {g.status} -> {body.status}")
    if body.status == GrievanceStatus.ASSIGNED and not g.officer_id:
        raise HTTPException(409, "use /assign to pick an officer")
    set_status(session, g, body.status, user, body.note or "")
    log_human(session, user, "status", g.id, f"STATUS_{body.status}", body.note)
    session.commit()
    return {"grievance_id": g.id, "status": g.status}


@router.get("/{gid}/fcaw")
def fcaw_scores(gid: str, request: Request, session: Session = Depends(get_session),
                domain: DomainConfig = Depends(get_domain)) -> dict:
    """Every case-level FCAW score (recommendations), computed from one shared signal cache. Internal scrutiny
    signals are withheld; a function with no evidence yet (e.g. no closure report) is null."""
    from app.core.fcaw.signals import SignalCache

    g = _load(session, gid)
    st = request.app.state
    cache = SignalCache(session, domain, st.profiles, st.tiers, delay_model=getattr(st, "delay_model", None),
                        now=st.clock.now() if hasattr(st, "clock") else None)
    out = {fn: cache.public(fn, g.id) for fn in ("priority", "delay_risk", "routing_confidence", "closure_risk",
                                                 "root_cause")}
    counts = cache.for_case(g.id).compute_count
    out.update(grievance_id=g.id, computed_signals=len(counts), recomputed_signals=sum(1 for n in counts.values() if n > 1))
    return out


@router.post("/{gid}/closure-report")
async def closure_report(gid: str, request: Request, officer_id: str = Form(min_length=1),
                         action_text: str = Form(min_length=5, max_length=2000), lat: float | None = Form(None),
                         lon: float | None = Form(None), taken_at: datetime | None = Form(None),
                         files: list[UploadFile] = File(default=[]), user: str = Depends(require_user),
                         session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Officer closure report with evidence -> Closure Verification Agent -> provisional close or human review."""
    from app.agents.nodes.closure import verify_closure
    from app.core.models.evidence import MAX_BYTES, extract_exif, find_reuse, image_dhash, sha256_bytes, store
    from app.db.models import ClosureReport, Evidence

    g = _load(session, gid)
    if g.officer_id != officer_id:
        raise HTTPException(403, "only the assigned officer can report a closure")
    if g.status not in (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED):
        raise HTTPException(409, f"case is {g.status}; nothing to close")
    if g.category_id not in domain.categories:
        raise HTTPException(409, "set a category before closing")
    settings = request.app.state.settings
    root = settings.evidence_dir or settings.repo_root / "data" / "evidence"
    blobs = []
    for f in files[:10]:
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "evidence file too large")
        if data:
            blobs.append((f.filename or "", data))
    stamp = taken_at if taken_at is None or taken_at.tzinfo else taken_at.replace(tzinfo=timezone.utc)
    set_status(session, g, GrievanceStatus.IN_PROGRESS, user, "closure report submitted")
    session.add(ClosureReport(grievance_id=g.id, officer_id=officer_id, action_text=action_text))
    evidence, reused = [], []
    for name, data in blobs:
        digest = sha256_bytes(data)
        phash = image_dhash(data)
        exif = extract_exif(data)
        has_exif_gps = exif.lat is not None and exif.lon is not None
        ev_lat = exif.lat if has_exif_gps else lat
        ev_lon = exif.lon if has_exif_gps else lon
        loc_source = "exif" if has_exif_gps else ("form" if (lat is not None and lon is not None) else None)
        ev_taken = exif.taken_at if exif.taken_at is not None else stamp
        store(root, g.id, name, data)
        reused += find_reuse(session, digest, phash, g.id)
        e = Evidence(grievance_id=g.id, officer_id=officer_id, sha256=digest, phash=phash,
                     taken_at=ev_taken, lat=ev_lat, lon=ev_lon, location_source=loc_source)
        session.add(e)
        evidence.append(e)
    log_human(session, user, "closure_report", g.id, "CLOSURE_REPORT",
              f"officer {officer_id}; evidence sha256 {', '.join(e.sha256[:12] for e in evidence) or 'none'}")
    deps = build_deps(request, session)
    out = verify_closure(deps, g, action_text, evidence, reused)
    session.commit()
    return {"grievance_id": g.id, "status": g.status, "evidence": [e.sha256 for e in evidence],
            "reused": reused, **out}


class CitizenIn(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    case_token: str | None = Field(default=None, max_length=100)
    feedback: str | None = Field(default=None, max_length=50)


class DisputeIn(CitizenIn):
    reason: str = Field(min_length=3, max_length=500)


def _citizen(g: Grievance, body: CitizenIn, request: Request) -> str:
    from app.core.closure_flow import verify_citizen

    ref = verify_citizen(g, body.phone, body.case_token, request.app.state.settings.hmac_secret)
    if ref is None:
        raise HTTPException(403, "phone number or case code does not match this grievance")
    return ref


@router.get("/{gid}/why")
def grievance_why(gid: str, request: Request, session: Session = Depends(get_session),
                  domain: DomainConfig = Depends(get_domain)) -> dict:
    from app.insights.why import why_card

    g = _load(session, gid)
    cm = getattr(request.app.state, "case_memory", None)
    return why_card(g, domain, cm)


@router.post("/{gid}/copilot-reply")
def grievance_copilot(gid: str, request: Request, user: str = Depends(require_user),
                      session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    from app.insights.why import copilot_reply

    g = _load(session, gid)
    return copilot_reply(g, domain, request.app.state.llm)


@router.post("/{gid}/confirm")
def confirm(gid: str, body: CitizenIn, request: Request, session: Session = Depends(get_session)) -> dict:
    """Citizen confirms a provisional closure -> CLOSED."""
    from app.core.closure_flow import status_event

    g = _load(session, gid)
    who = _citizen(g, body, request)
    if g.status != GrievanceStatus.PROVISIONALLY_CLOSED:
        raise HTTPException(409, f"case is {g.status}; only a provisional closure can be confirmed")
    from app.privacy.redact import redact

    feedback = redact(body.feedback).text if body.feedback else "no feedback"
    status_event(session, g, GrievanceStatus.CLOSED, "CITIZEN", who, f"citizen confirmed ({feedback})")
    clock = getattr(request.app.state, "clock", None)
    g.closed_at = clock.now() if clock else datetime.now(timezone.utc)
    session.add(g)
    log_human(session, who, "citizen", g.id, "CITIZEN_CONFIRM", feedback)
    session.commit()
    return {"grievance_id": g.id, "status": g.status}


@router.post("/{gid}/dispute")
def dispute(gid: str, body: DisputeIn, request: Request, session: Session = Depends(get_session),
            domain: DomainConfig = Depends(get_domain)) -> dict:
    """Citizen disputes a claimed closure (provisional, or pending senior verification) -> automatic reopen."""
    from app.core.closure_flow import open_closure_items, reopen
    from app.privacy.redact import redact

    g = _load(session, gid)
    who = _citizen(g, body, request)
    pending = g.status == GrievanceStatus.IN_PROGRESS and bool(open_closure_items(session, g))
    if g.status != GrievanceStatus.PROVISIONALLY_CLOSED and not pending:
        raise HTTPException(409, f"case is {g.status}; there is no claimed closure to dispute")
    reason = redact(body.reason).text
    reopen(session, g, domain, who, "CITIZEN", f"citizen dispute: {reason}")
    log_human(session, who, "citizen", g.id, "DISPUTE_REOPEN", reason)
    session.commit()
    return {"grievance_id": g.id, "status": g.status, "officer_id": g.officer_id, "priority": g.priority,
            "due_at": g.due_at}
