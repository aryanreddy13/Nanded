import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, field_validator
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from app.agents.i18n import t
from app.agents.nodes.intake import DraftOut
from app.api.deps import (is_supervisor, maybe_citizen, maybe_officer, build_deps, get_domain, get_session, get_settings_dep, require_officer,
                          require_supervisor, require_user)
from app.api.human import log_human, set_status
from app.core.fcaw.profiles import Tiers
from app.core.models.duplicates import fingerprint
from app.core.lifecycle import can_transition
from app.core.own_work import ACK, acknowledged, involved, own_cases
from app.insights import recurrence
from app.notify.channels import Notifier, OutgoingMessage, is_placeholder
from app.notify.confidential import notify_confidential
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.core import anonymity, citizen_photos, citizen_questions, escalation, first_response, handover, processing, rework, same_problem, tasks
from app.core.policy.shield import apply_shield
from app.agents.logging import log_ai
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.db.models import (Alert, CaseFollower, CaseTransfer, CitizenPhoto, CitizenUpdate, CycleState, DetailRequest, Draft, Grievance, GrievanceStatus, HistoricalCase, LedgerEntry, OutboxMessage, ReviewItem,
                           StatusEvent, SubmissionIdempotency)
from app.domain.models import DomainConfig, Officer
from app.privacy.identity import hmac_identity, new_case_token, normalise_phone
from app.privacy.redact import redact
from app.rules import questions
from app.rules.activate import OPEN, answers_of, settle

router = APIRouter(prefix="/api/grievances", tags=["grievances"])


class SubmitIn(BaseModel):
    draft_id: str = Field(min_length=1)
    confirm: StrictBool
    phone: str | None = Field(default=None, max_length=20)
    allow_unverified_location: bool = False
    different: bool = False  # the citizen saw a case they have already, or one of others, and says that this is another problem
    anonymous: bool = False  # officers see the citizen's details only after asking for them
    idempotency_key: str | None = Field(default=None, max_length=128)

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


def can_see(g: Grievance, officer: Officer | None) -> bool:
    """Who may read a case's words and photos: the supervisor, the department that has it, and for an ordinary
    case everybody who works on it. Without a login (a citizen tracking it) `officer` is None."""
    hidden = is_hidden(g) or (g.shield_token_hash is not None and g.ai_unsure and g.accepted_at is None)  # sent as unclear, and nobody has said yet what it is
    return not hidden or (officer is not None and (is_supervisor(officer) or officer.officer_id == g.officer_id))


def _sent_before(session: Session, body: "SubmitIn") -> JSONResponse | None:
    """The answer to a complaint that was sent twice because the first answer got lost. The key alone proves nothing: it
    has to come with the draft it was used for. A private case code exists only in that lost answer, so a new one is made."""
    used = session.get(SubmissionIdempotency, body.idempotency_key)
    if used is None:
        return None
    draft, g = session.get(Draft, body.draft_id), session.get(Grievance, used.grievance_id)
    if g is None or draft is None or draft.grievance_id != g.id:
        raise HTTPException(409, "this key was already used for another complaint")
    out = {"grievance_id": g.id, "status": g.status.value, "idempotent": True}
    if g.shield_token_hash and datetime.now(timezone.utc) - rework.aware(g.submitted_at) < CODE_AGAIN:
        out["case_token"], g.shield_token_hash = new_case_token()
        session.add(g)
        log_human(session, "citizen:case-code:" + g.id, "citizen", g.id, "CASE_CODE_REISSUED")
        session.commit()
    return JSONResponse(out, status_code=200)


CODE_AGAIN = timedelta(minutes=30)


@router.post("", status_code=201)
def submit(body: SubmitIn, request: Request, session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain), settings=Depends(get_settings_dep)) -> dict:
    if body.confirm is not True:
        raise HTTPException(400, "the citizen must confirm the draft (confirm: true)")
    if body.idempotency_key:
        again = _sent_before(session, body)
        if again is not None:
            return again
    row = session.get(Draft, body.draft_id)
    if row is None:
        raise HTTPException(404, "draft not found")
    repeat = _taken_as_repeat(session, row) if body.different else None
    if row.confirmed and repeat is None:
        raise HTTPException(409, {"detail": "draft already submitted", "grievance_id": row.grievance_id})
    draft = DraftOut(**json.loads(row.payload_json))
    unverified_submit = (
        not draft.ready_to_confirm
        and body.allow_unverified_location
        and draft.allow_unverified_location
        and not draft.location.taluka
    )
    if not draft.ready_to_confirm and not unverified_submit:
        raise HTTPException(409, {"detail": "draft incomplete", "missing_details": draft.missing_details})

    now = datetime.now(timezone.utc)
    cat = domain.rule(draft.category_suggestion.category_id, draft.location.taluka) if draft.category_suggestion else None
    if draft.category_suggestion and cat is None:
        raise HTTPException(409, "this category no longer exists; choose another one")
    asks = [f for f in questions.open_questions(domain, cat, draft.answers) if f not in draft.skipped]
    if asks and not unverified_submit and not draft.emergency:  # the policy changed after the citizen saw the draft
        raise HTTPException(409, {"code": "questions", "message": "one more detail is needed", "missing_details": asks,
                                  "questions": questions.show(domain, asks)})
    shield = apply_shield(draft.raw_text, cat, domain) if cat else None
    citizen = maybe_citizen(request) or (hmac_identity(body.phone, settings.hmac_secret) if body.phone else None)
    if (shield and shield.hide_identity) or cat is None:
        citizen = None  # identity hiding, or uncategorised (might be sensitive): store nothing linkable
    # A case without a stored identity needs a private code, or its citizen could never confirm or dispute it.
    code, code_hash = (shield.token, shield.token_hash) if shield and shield.active else new_case_token() if cat is None else (None, None)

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
        anonymous=body.anonymous,
        shield_token_hash=code_hash,
        citizen_hmac=citizen,
        submitted_at=now,
        due_at=now + timedelta(days=cat.sla_days if cat else 1),
        policy_version=domain.policy_version,
        answers_json=json.dumps(draft.answers, ensure_ascii=False) if draft.answers else None,
    )
    probe = Grievance(id="probe", **fields)
    fingerprint(probe, domain)
    fields.update(h3_cell=probe.h3_cell, same_issue_fp=probe.same_issue_fp, same_person_fp=probe.same_person_fp)
    fields["area_cell"] = row.area_cell if same_problem.takes_part(probe) else None
    known = None if body.different else same_problem.mine(session, domain, citizen, fields["category_id"], fields["area_cell"], fields["taluka"], fields["locality"])
    if known and known[1] and same_problem.takes_part(probe):  # the citizen has this case already: their words go to it, no new record
        return _repeat(request, session, domain, row, draft, known[0], citizen)
    for attempt in range(5):  # IDs are sequential; retry if a concurrent submit took ours
        g = Grievance(id=next_grievance_id(session), **fields)
        session.add(g)
        session.add(StatusEvent(grievance_id=g.id, from_status=None, to_status=g.status, actor="CITIZEN",
                                note="citizen confirmed draft"))
        processing.queue(session, g, now)
        first_response.expected(session, domain, g)
        row.confirmed = True
        row.grievance_id = g.id
        session.add(row)
        if repeat is not None:
            session.get(CitizenUpdate, repeat).moved_to = g.id  # kept, and shown with the case it belongs to
        if body.idempotency_key:
            session.add(SubmissionIdempotency(
                idempotency_key=body.idempotency_key,
                grievance_id=g.id,
                owner_ref=citizen or row.session_id,
            ))
        try:
            session.commit()
            break
        except IntegrityError:
            session.rollback()
            if body.idempotency_key:
                again = _sent_before(session, body)
                if again is not None:
                    return again
            row = session.get(Draft, body.draft_id)
            if attempt == 4:
                raise HTTPException(503, "could not allocate a grievance id, please retry")
    # Primary DB persistence succeeded: now safely clean up any temporary Redis draft
    ts = getattr(request.app.state, "temp_state", None)
    if ts is not None:
        for cand_owner in (f"anon:{row.session_id}", f"citizen:{citizen[:24]}" if citizen else None):
            if not cand_owner:
                continue
            try:
                ts.delete("draft", body.draft_id, cand_owner)
            except Exception:
                pass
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
    citizen_photos.attach(session, row.session_id, g)
    if repeat is not None:
        for photo in json.loads(session.get(CitizenUpdate, repeat).photos_json or "[]"):
            session.get(CitizenPhoto, photo).grievance_id = g.id
    announce(session, domain, g, "registered", now=now)
    session.commit()
    trigger_notify(request, g.id)
    notify_confidential(request.app, g, "filed")
    # The complaint is safe and the citizen has its number. Everything else runs side by side and nobody waits for it.
    checks = request.app.state.processor
    if unverified_submit:  # no model needed: the supervisor sees it before any other check
        checks.run_now(g.id, "assignment")
    checks.start(g.id)
    _count(session, domain, g)
    session.refresh(g)
    out = {"grievance_id": g.id, "status": g.status, "people": same_problem.people(session, [g])[g.id]}
    if code:
        out["case_token"] = code  # returned exactly once
    return out


def _count(session: Session, domain: DomainConfig, g: Grievance) -> None:
    """Many cases from one phone, many citizens in one place: the supervisor hears of it. It never stops a complaint."""
    try:
        same_problem.many_cases(session, domain, g, rework.aware(g.submitted_at))
        same_problem.look_for_disaster(session, domain, g, rework.aware(g.submitted_at))
    except Exception:
        session.rollback()
        logging.getLogger("nyaya.same").exception("counting the reports around a new complaint failed")


def _taken_as_repeat(session: Session, row: Draft) -> int | None:
    """The update a draft became when it looked like a case the citizen has already."""
    return session.exec(select(CitizenUpdate.id).where(CitizenUpdate.draft_id == row.id, CitizenUpdate.kind == "repeat", CitizenUpdate.moved_to.is_(None))).first() if row.confirmed else None


def _repeat(request: Request, session: Session, domain: DomainConfig, row: Draft, draft: DraftOut, g: Grievance, citizen: str) -> JSONResponse:
    """The same citizen reports the same problem again: no new record, nothing they said is lost."""
    f, now, draft_id, photos = same_problem.follower_of(session, g.id, citizen), _now(request), row.id, []

    def also(record) -> None:
        d = session.get(Draft, draft_id)
        d.confirmed, d.grievance_id = True, g.id
        session.add(d)
        photos.extend(citizen_photos.attach(session, d.session_id, session.get(Grievance, g.id)))

    done = same_problem.add_update(session, domain, g.id, same_problem.ref(citizen), f.id if f else None, "repeat", redact(draft.raw_text).text, draft.language, now,
                                   emergency=bool(draft.emergency), draft_id=draft_id, also=also)
    if photos:
        session.get(CitizenUpdate, done["id"]).photos_json = json.dumps(photos)
        session.commit()
    log_ai(build_deps(request, session), tool="intake", record_id=g.id, decision="RESUBMISSION_EXISTING", confidence=1.0,
           summary=f"same citizen re-reported {g.category_id} in the same place; existing case returned, no new record", policy_rule=None)
    trigger_notify(request, g.id)
    session.refresh(g)
    out = {"grievance_id": g.id, "resubmission": True, "status": g.status.value, "emergency": done["emergency"], "banner": t("emergency_banner", draft.language) if done["emergency"] else None,
           "same": same_problem.match(session, domain, "mine", g, True, draft.language)}
    return JSONResponse(jsonable_encoder(out), status_code=200)


HIDDEN = "[SENSITIVE_CASE_TEXT_HIDDEN]"


def _load(session: Session, gid: str) -> Grievance:
    g = session.get(Grievance, gid)
    if g is None:
        raise HTTPException(404, "grievance not found")
    return g


def _mine(session: Session, gid: str, me: Officer) -> Grievance:
    """The case, for the supervisor and the departments that work on it."""
    g = _load(session, gid)
    if not involved(session, g, me):
        raise HTTPException(403, "another department has this case")
    return g


def _plain_policy_summary(v: dict, g: Grievance) -> str:
    rule = v.get("policy_rule") or ""
    reason = v.get("policy_reason") or ""
    if g.sensitive or rule == "RULE-1":
        return "Confidential: no AI reads it, and people of the protected department decide"
    if rule == "OUT_OF_JURISDICTION":
        return "Needs human review: location is outside configured jurisdiction"
    if g.status == GrievanceStatus.HUMAN_REVIEW:
        return "Unidentified: the supervisor chooses the department"
    if g.ai_unsure and g.accepted_at is None:
        return "The AI is unsure: the department checks it"
    if g.status in (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        return "Sent to its department"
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
def list_grievances(request: Request, status: GrievanceStatus | None = None, limit: int = 100, sort: Literal["newest", "people"] = "newest",
                    officer: Officer = Depends(require_officer),
                    session: Session = Depends(get_session),
                    domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    tiers = getattr(request.app.state, "tiers", None) or Tiers()
    q = select(Grievance).order_by(Grievance.emergency.desc(), Grievance.submitted_at.desc(), Grievance.id.desc())
    if status:
        q = q.where(Grievance.status == status)
    if not is_supervisor(officer):
        q = q.where(own_cases(officer.officer_id))
    if sort == "people":  # emergencies and people who need help themselves stay on top
        n = select(func.count()).select_from(CaseFollower).where(CaseFollower.grievance_id == Grievance.id).correlate(Grievance).scalar_subquery()
        q = q.order_by(None).order_by(Grievance.emergency.desc(), n.desc(), Grievance.submitted_at.desc(), Grievance.id.desc())
    rows = session.exec(q.limit(max(1, min(limit, 500)))).all()  # counted after the choice: nobody's cases fall behind those of others
    ids, now = {g.id for g in rows}, _now(request)
    again = rework.latest(session, [g.id for g in rows if g.rework_due_at])
    ai = _ai_view(session, ids)
    people, urgent = same_problem.people(session, rows), same_problem.urgent_ids(session, ids)
    dups, alerts = defaultdict(list), defaultdict(set)
    asked = set(session.exec(select(CaseTransfer.grievance_id).where(CaseTransfer.state == "asked")))
    for item in session.exec(select(ReviewItem).where(ReviewItem.kind == "dup", ReviewItem.state.in_(("open", "info_requested")))):
        dups[item.grievance_id].append(item.related_id)
    for a in session.exec(select(Alert).where(Alert.acknowledged_by.is_(None), Alert.grievance_id.is_not(None))):
        alerts[a.grievance_id].add(a.kind)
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
            "summary_en": g.summary_en if can_see(g, officer) else None,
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
            "delay": {"p_miss": g.p_miss, "label": "recommendation"},
            "incident_id": g.incident_id,
            "people": people[g.id],
            "urgent": g.id in urgent,
            "main_case_id": g.main_case_id,
            "link_kind": g.link_kind,
            "possible_duplicates": dups[g.id],  # suggestions until a human links them (RULE-4)
            "open_alerts": sorted(alerts[g.id]),
            "submitted_at": g.submitted_at,
            "due_at": g.due_at,
            "original_status": rework.original_status(g, now),
            "rework": {"round": r.round, "due_at": r.due_at} if (r := again.get(g.id)) else None,
            "closed_at": g.closed_at,
            "handover": {"waiting": handover.waits(g), "ai_unsure": bool(g.ai_unsure) and g.accepted_at is None, "accepted_at": g.accepted_at, "transfers": g.transfers or 0,
                         "supervisor_decides": g.id in asked},
        })
    return out


def _now(request: Request) -> datetime:
    clock = getattr(request.app.state, "clock", None)
    return clock.now() if clock else datetime.now(timezone.utc)


def _open_questions(g: Grievance, domain: DomainConfig) -> list[str]:
    if g.status not in OPEN:
        return []
    return questions.open_questions(domain, domain.rule(g.category_id, g.taluka), answers_of(g))


def _answers_view(g: Grievance, domain: DomainConfig) -> list[dict]:
    out = []
    for name, value in answers_of(g).items():
        f = domain.fields.get(name)
        shown = ("Yes" if value else "No") if isinstance(value, bool) else questions.option(domain, f, value, "en") if f and f.type == "enum" else value
        out.append({"field": name, "question": f.prompt if f else name.replace("_", " ").capitalize(), "answer": shown,
                    "current": bool(f and questions.clean(f, value) is not None)})
    return out


@router.get("/{gid}")
def get_grievance(gid: str, request: Request, session: Session = Depends(get_session), officer: Officer | None = Depends(maybe_officer),
                  domain: DomainConfig = Depends(get_domain)) -> dict:
    """Open to the citizen tracking a case; how urgent it is judged to be is for officers only. A department opens only the cases it has or works on."""
    g = _load(session, gid)
    if officer and not involved(session, g, officer):
        raise HTTPException(403, "another department has this case")
    events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == gid).order_by(StatusEvent.id)).all()
    return {
        "grievance_id": g.id, "status": g.status, "category_id": g.category_id, "department_id": g.department_id,
        "officer_id": g.officer_id, "taluka": g.taluka, "locality": g.locality, "language": g.language,
        "needs_code": bool(g.shield_token_hash and not g.citizen_hmac),  # the private code is the citizen's only proof
        # A supervisor reads the citizen's own words; phone numbers and names stay masked for everyone else.
        "description": HIDDEN if not can_see(g, officer) else g.description if _full_words(session, g, officer) else g.description_redacted,
        "anonymous": bool(g.anonymous), "details_requested": anonymity.asked(session, g, officer) if officer else None,
        "summary_en": g.summary_en if can_see(g, officer) else None, "sentiment": g.sentiment,
        "priority": g.priority if officer else None,
        "priority_score": {"value": g.priority_score, "label": "recommendation"} if officer else None,
        "delay": {"p_miss": g.p_miss, "eta_low": g.eta_low, "eta_high": g.eta_high, "label": "recommendation"},
        "incident_id": g.incident_id,
        "sensitive": g.sensitive, "submitted_at": g.submitted_at, "due_at": g.due_at,
        "deadlines": rework.view(g, rework.rounds(session, gid), events, _now(request)),
        "policy_version": g.policy_version or 1, "department_name": questions.department_names(domain, g.department_id),
        "evidence_mode": rule.evidence_mode if officer and (rule := domain.rule(g.category_id, g.taluka)) else None,
        "acknowledged": acknowledged(events) if officer else None,
        "departments": tasks.for_citizen(session, domain, g),
        "stage": escalation.stage(session, g),
        **same_problem.view(session, domain, g, officer is not None, officer is not None and can_see(g, officer), None if officer else maybe_citizen(request)),
        "handover": handover.view(session, domain, g, officer),
        "policy_changes": questions.case_changes(session, domain, gid),
        "first_response": first_response.view(session, gid),
        "processing": processing.view(session, gid, can_see(g, officer)) if officer else None,
        "asked_by_department": citizen_questions.view(session, gid, officer is not None and can_see(g, officer)),
        "questions": questions.show(domain, _open_questions(g, domain)),  # asked, never the answers: this page is public
        "answers": _answers_view(g, domain) if officer and can_see(g, officer) else None,
        "history": [{"from": e.from_status, "to": e.to_status, "actor": e.actor, "by_supervisor": e.actor == "HUMAN" and e.user_id == domain.accounts.supervisor_id, "at": e.at,
                     "note": None if officer is None and handover.confidential(g) and e.to_status == GrievanceStatus.ASSIGNED else e.note} for e in events],
    }


@router.post("/{gid}/processing/{kind}/retry")
def retry_check(gid: str, kind: str, request: Request, user: str = Depends(require_supervisor), session: Session = Depends(get_session)) -> dict:
    """Make a check again that was given up after several attempts. What it had done already is not done twice."""
    g = _load(session, gid)
    if kind not in processing.WORK:
        raise HTTPException(404, "there is no such check")
    if not processing.ask_again(session, gid, kind):
        session.rollback()
        raise HTTPException(409, "only a check that failed can be made again")
    log_human(session, user, "processing", g.id, "CHECK_REPEATED", kind)
    session.commit()
    request.app.state.processor.start(gid)
    return {"grievance_id": gid, "processing": processing.view(session, gid, True)}


def _full_words(session: Session, g: Grievance, officer: Officer | None) -> bool:
    """The citizen's own words, with names and numbers: for supervisors; of an anonymous citizen only for who asked."""
    return anonymity.asked(session, g, officer) if g.anonymous else officer is not None and is_supervisor(officer)


class DetailsIn(BaseModel):
    reason: str = Field(max_length=300)

    @field_validator("reason")
    @classmethod
    def _said(cls, v: str) -> str:
        if len(v.strip()) < 5:
            raise ValueError("say why you need the details")
        return v.strip()


@router.post("/{gid}/details-request")
def request_details(gid: str, body: DetailsIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    """An officer asks to see the details of a citizen who chose to stay anonymous. They are shown to this officer from then
    on and to nobody else; the reason goes into the case's history, where the citizen reads it, and the audit log."""
    from app.core.closure_flow import notify_citizen

    g = _load(session, gid)
    if not can_see(g, me) or not (is_supervisor(me) or session.exec(select(Grievance.id).where(Grievance.id == gid, own_cases(me.officer_id))).first()):
        raise HTTPException(403, "only the supervisor or who works on this case can ask for the details")
    if not g.anonymous:
        raise HTTPException(409, "this citizen did not ask to stay anonymous")
    if not anonymity.asked(session, g, me):
        reason = redact(body.reason).text
        session.add(DetailRequest(grievance_id=gid, officer_id=me.officer_id, reason=reason))
        session.add(StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=me.officer_id,
                                note=f"{me.officer_id} asked to see the citizen's details: {reason}"))
        notify_citizen(session, g, "details_requested")
        log_human(session, me.officer_id, "details_request", gid, "DETAILS_REQUESTED", reason)
        try:
            session.commit()
        except IntegrityError:  # the same request at the same moment
            session.rollback()
        trigger_notify(request, gid)
    return {"grievance_id": gid, "details_requested": True}


def _recipient(ref: str) -> str:
    """Who a message went to, without the citizen's pseudonym."""
    kind, _, name = ref.partition(":")
    if kind in ("citizen", "hmac"):
        return "Citizen"
    if is_placeholder(ref):
        return f"{ref} (mock)"
    return f"{kind.title()} {name}" if name else ref


@router.get("/{gid}/messages")
def messages(gid: str, session: Session = Depends(get_session), officer: Officer = Depends(require_officer)) -> list[dict]:
    """Everything sent about this case: citizen and officer messages and department webhook calls."""
    hidden = not can_see(_mine(session, gid, officer), officer)
    return [{"id": m.id, "channel": m.channel, "to": _recipient(m.recipient_ref), "template": m.template,
             "body": HIDDEN if hidden and m.channel != "webhook" else m.body_redacted,
             "delivered": m.delivered, "failed": bool(m.failed), "attempts": m.attempts or 0,
             "last_error": m.last_error, "at": m.created_at}
            for m in session.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid).order_by(OutboxMessage.id))]


@router.get("/{gid}/photos")
def photos(gid: str, session: Session = Depends(get_session), officer: Officer = Depends(require_officer)) -> list[dict]:
    """The citizen's photos of the problem, for everyone who may read the case.
    Capture location/time are returned only to logged-in officers and never for sensitive, identity-hiding, or uncategorised cases (RULE-6)."""
    g = _mine(session, gid, officer)
    if not can_see(g, officer):
        return []
    allow_meta = not g.sensitive and not g.identity_hiding and g.category_id is not None and anonymity.shown(session, g, officer)
    return [{
        "id": p.id,
        "at": p.created_at,
        **({"lat": p.lat, "lon": p.lon, "accuracy_m": p.accuracy_m, "captured_at": p.captured_at} if allow_meta else {}),
    } for p in citizen_photos.of_case(session, gid)]


@router.get("/{gid}/photos/{photo_id}")
def photo_file(gid: str, photo_id: str, officer: Officer = Depends(require_officer), session: Session = Depends(get_session),
               settings=Depends(get_settings_dep)) -> FileResponse:
    path = citizen_photos.file_of(session, settings, gid, photo_id) if can_see(_mine(session, gid, officer), officer) else None
    if path is None:
        raise HTTPException(404, "photo not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/{gid}/precedents")
def precedents(gid: str, officer: Officer = Depends(require_officer), *, request: Request, session: Session = Depends(get_session),
               domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """The most similar past cases and how they were solved. Evidence for whoever may read the case."""
    g = _mine(session, gid, officer)
    memory = getattr(request.app.state, "case_memory", None)
    if memory is None or not can_see(g, officer):
        return []
    out = []
    for h in memory.similar(g.english_text or g.description_redacted, k=5):
        past = session.get(HistoricalCase, h.grievance_id)
        if past is None or ((h.sensitive or past.sensitive or past.identity_hiding) and not is_supervisor(officer)):
            continue
        cat = domain.categories.get(h.category_id)
        out.append({"id": h.grievance_id, "category": f"{cat.category} / {cat.subcategory}" if cat else h.category_id,
                    "taluka": past.broad_location_taluka, "complaint": redact(past.complaint_text).text,
                    "resolution": redact(past.resolution_text).text, "outcome": h.outcome, "similarity": h.similarity,
                    "resolution_days": h.resolution_days, "citizen_feedback": h.citizen_feedback, "label": "recommendation"})
    return out


@router.get("/{gid}/trace")
def trace(gid: str, officer: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    """Link to this case's (masked) agent trace in Langfuse; null when tracing is off or unreachable."""
    from app.observability.tracing import trace_url

    return {"url": trace_url(_mine(session, gid, officer).id)}


class StatusIn(BaseModel):
    status: GrievanceStatus  # REJECTED does not exist (RULE-3)
    note: str | None = Field(default=None, max_length=500)


@router.post("/{gid}/acknowledge")
def acknowledge(gid: str, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    """The officer who has the case, or a part of its work, says that it has reached them. Once each; nothing else changes."""
    g = _load(session, gid)
    if session.exec(select(Grievance.id).where(Grievance.id == gid, own_cases(me.officer_id))).first() is None:
        raise HTTPException(403, "only who has this case or a part of its work can acknowledge it")
    events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == gid).order_by(StatusEvent.id)).all()
    if g.status != GrievanceStatus.CLOSED and me.officer_id not in [a["officer_id"] for a in acknowledged(events)]:
        event = StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=me.officer_id, note=ACK)
        session.add(event)
        log_human(session, me.officer_id, "acknowledge", gid, "ACKNOWLEDGED")
        session.commit()
        events = [*events, event]
    return {"grievance_id": gid, "acknowledged": acknowledged(events)}


@router.patch("/{gid}/status")
def change_status(gid: str, body: StatusIn, request: Request, me: Officer = Depends(require_officer),
                  session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    g = _load(session, gid)
    if body.status in (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        raise HTTPException(409, "a case is closed through a closure report and the citizen's confirmation, "
                                 "not by changing its status")
    if not can_transition(g.status, body.status):
        raise HTTPException(409, f"illegal transition {g.status} -> {body.status}")
    if body.status == GrievanceStatus.ASSIGNED:
        raise HTTPException(409, "a case is given to a department by the supervisor, or by a transfer")
    user = me.officer_id
    if user != g.officer_id and not is_supervisor(me):
        raise HTTPException(403, "another department has this case")
    if handover.pending(session, gid):
        raise HTTPException(409, "the supervisor decides about the transfer first")
    if handover.waits(g):
        if user != g.officer_id:
            raise HTTPException(409, "the department has not accepted this case yet")
        if body.status == GrievanceStatus.IN_PROGRESS:  # who begins the work accepts the case
            handover.accept(session, domain, gid, me, _now(request), body.note or "")
            trigger_notify(request, gid)
            return {"grievance_id": gid, "status": _load(session, gid).status}
    set_status(session, g, body.status, user, body.note or "")
    log_human(session, user, "status", g.id, f"STATUS_{body.status}", body.note)
    if body.status == GrievanceStatus.IN_PROGRESS:
        announce(session, domain, g, "in_progress")
    session.commit()
    trigger_notify(request, g.id)
    return {"grievance_id": g.id, "status": g.status}


@router.get("/{gid}/fcaw")
def fcaw_scores(gid: str, request: Request, officer: Officer = Depends(require_officer), session: Session = Depends(get_session),
                domain: DomainConfig = Depends(get_domain)) -> dict:
    """Every case-level FCAW score (recommendations), computed from one shared signal cache. Internal scrutiny
    signals are withheld; a function with no evidence yet (e.g. no closure report) is null."""
    from app.core.fcaw.signals import SignalCache

    g = _mine(session, gid, officer)
    st = request.app.state
    cache = SignalCache(session, domain, st.profiles, st.tiers, delay_model=getattr(st, "delay_model", None),
                        now=st.clock.now() if hasattr(st, "clock") else None)
    out = {fn: cache.public(fn, g.id) for fn in ("priority", "delay_risk", "routing_confidence", "closure_risk",
                                                 "root_cause")}
    counts = cache.for_case(g.id).compute_count
    out.update(grievance_id=g.id, computed_signals=len(counts), recomputed_signals=sum(1 for n in counts.values() if n > 1))
    return out


@router.post("/{gid}/closure-report")
async def closure_report(gid: str, request: Request, officer_id: str | None = Form(None),
                         action_text: str = Form(min_length=5, max_length=2000), lat: float | None = Form(None),
                         lon: float | None = Form(None), taken_at: datetime | None = Form(None),
                         stages: list[str] = Form(default=[]),
                         files: list[UploadFile] = File(default=[]), user: str = Depends(require_user),
                         session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The department's closure report with evidence -> Closure Verification Agent + Extension 04 VerificationCycle."""
    from app.agents.nodes.closure import verify_closure
    from app.core import verification as ver
    from app.core.models.evidence import MAX_BYTES, find_reuse, image_dhash, report_fingerprint, sha256_bytes, store
    from app.core.closure_flow import open_closure_items
    from app.db.models import ClosureFingerprint, ClosureReport, Evidence
    from app.evidence import metadata as ev_meta
    from app.vision.closure import check_photos

    g = _load(session, gid)
    officer_id = officer_id or user  # the login counts; older apps still send it
    if g.officer_id != officer_id or user != officer_id:
        raise HTTPException(403, "only the department that has the case can report a closure")
    if handover.pending(session, gid):
        raise HTTPException(409, "the supervisor decides about the transfer first")
    if g.status not in (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED):
        raise HTTPException(409, f"case is {g.status}; nothing to close")
    if g.category_id not in domain.categories:
        raise HTTPException(409, "set a category before closing")
    tasks.require_done(session, g.id)  # every department first
    if open_closure_items(session, g):
        raise HTTPException(409, "a closure report for this case is already waiting for the supervisor")
    settings = request.app.state.settings
    root = settings.evidence_dir or settings.repo_root / "data" / "evidence"
    if len(files) > 10:
        raise HTTPException(422, "at most 10 photos or documents")
    blobs = []
    for idx, f in enumerate(files):
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "evidence file too large")
        if data:
            if ev_meta.media_type(data) is None:
                raise HTTPException(415, "unsupported evidence file type")
            raw_stage = stages[idx] if idx < len(stages) else "after"
            stage = raw_stage if raw_stage in ("before", "after", "document") else "after"
            blobs.append((f.filename or "", data, stage))
    if g.accepted_at is None:  # who reports the work as done has accepted the case
        g.accepted_at, g.ai_unsure = _now(request), False
    stamp = taken_at if taken_at is None or taken_at.tzinfo else taken_at.replace(tzinfo=timezone.utc)
    set_status(session, g, GrievanceStatus.IN_PROGRESS, user, "closure report submitted")
    session.add(ClosureFingerprint(grievance_id=g.id, sha256=report_fingerprint(
        g.id, officer_id, action_text, [sha256_bytes(d) for _, d, _ in blobs])))
    filed = ClosureReport(grievance_id=g.id, officer_id=officer_id, action_text=action_text)
    session.add(filed)
    try:
        session.flush()
    except IntegrityError as e:
        session.rollback()
        raise HTTPException(409, "this exact report was already submitted for this case; add what is new") from e
    for old in open_closure_items(session, g, asked=True):  # this report answers the request for more information
        old.state = "superseded"
        session.add(old)
    evidence, reused = [], []
    for name, data, stage in blobs:
        digest = sha256_bytes(data)
        phash = image_dhash(data)
        store(root, g.id, name, data)
        for hit in find_reuse(session, digest, phash, g.id):
            reused.append(hit)
        e = Evidence(grievance_id=g.id, officer_id=officer_id, report_id=filed.id, sha256=digest, phash=phash,
                     taken_at=stamp, lat=lat, lon=lon, stage=stage)
        session.add(e)
        evidence.append(e)
    session.flush()
    log_human(session, user, "closure_report", g.id, "CLOSURE_REPORT",
              f"officer {officer_id}; evidence sha256 {', '.join(e.sha256[:12] for e in evidence) or 'none'}")
    deps = build_deps(request, session)
    vision, photo = request.app.state.vision, None
    after_blobs = [d for _, d, st in blobs if st == "after"]
    if vision and after_blobs and not g.sensitive:  # sensitive evidence is for human eyes only
        photo = await run_in_threadpool(check_photos, vision, after_blobs, g.category_id, domain,
                                        settings.repo_root)
    cycle, ver_report = ver.open_cycle_on_report(
        session, domain, root, g, filed, evidence, blobs, reused,
        reported_at=stamp, still_shows=(bool(photo.still_shows) if photo else None),
        now=_now(request), officer_id=officer_id,
    )
    out = await run_in_threadpool(verify_closure, deps, g, action_text, evidence, reused, photo, vision.model if vision else "")
    session.commit()
    session.refresh(cycle)
    trigger_notify(request, g.id)
    return {"grievance_id": g.id, "status": g.status, "evidence": [e.sha256 for e in evidence],
            "reused": reused, "verification_cycle_id": cycle.id, "verification_state": cycle.state,
            "verification_report": ver_report, **out}


@router.get("/{gid}/closure-reports")
def closure_reports(gid: str, session: Session = Depends(get_session), officer: Officer = Depends(require_officer), domain: DomainConfig = Depends(get_domain)) -> dict:
    """What the department reported as done, newest first, for everyone who may read the case. `waiting`: the supervisor
    still has to verify one. Exact positions are left out for sensitive cases (RULE-6)."""
    from app.core.closure_flow import open_closure_items
    from app.db.models import ClosureReport, Evidence

    g = _mine(session, gid, officer)
    if not can_see(g, officer):
        return {"waiting": False, "reports": []}
    rows = list(session.exec(select(ClosureReport).where(ClosureReport.grievance_id == gid).order_by(ClosureReport.id.desc())))
    files = list(session.exec(select(Evidence).where(Evidence.grievance_id == gid).order_by(Evidence.id)))
    newest = rows[0].id if rows else None  # files from before reports and files were linked are shown with the newest
    return {"waiting": bool(open_closure_items(session, g)), "reports": [{
        "id": r.id, "officer_id": r.officer_id, "department_name": o.name if (o := domain.officers.get(r.officer_id)) else None, "action_text": r.action_text, "at": r.created_at,
        "files": [{"id": e.id, "taken_at": e.taken_at, "has_location": e.lat is not None,
                   **({} if g.sensitive or g.identity_hiding else {"lat": e.lat, "lon": e.lon})}
                  for e in files if (e.report_id or newest) == r.id],
    } for r in rows]}


@router.get("/{gid}/evidence/{evidence_id}")
def evidence_file(gid: str, evidence_id: int, officer: Officer = Depends(require_officer), session: Session = Depends(get_session),
                  settings=Depends(get_settings_dep)) -> FileResponse:
    from app.core.models.evidence import find_file
    from app.db.models import Evidence

    e = session.get(Evidence, evidence_id)
    root = settings.evidence_dir or settings.repo_root / "data" / "evidence"
    path = find_file(root, gid, e.sha256) if e and e.grievance_id == gid and can_see(_mine(session, gid, officer), officer) else None
    if path is None:
        raise HTTPException(404, "file not found")
    kind = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix, "application/octet-stream")
    return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


class CitizenIn(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    case_token: str | None = Field(default=None, max_length=100)
    feedback: str | None = Field(default=None, max_length=50)


class DisputeIn(CitizenIn):
    verified: str | None = Field(default=None, max_length=300)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _said(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("say what is not fixed")
        return v.strip()


def _citizen(g: Grievance, body: CitizenIn, request: Request) -> str:
    from app.core.closure_flow import verify_citizen

    ref = verify_citizen(g, body.phone, body.case_token, request.app.state.settings.hmac_secret, maybe_citizen(request))
    if ref is None:
        raise HTTPException(403, "phone number or case code does not match this grievance")
    return ref


@router.get("/{gid}/why")
def grievance_why(gid: str, request: Request, lang: Literal["mr", "hi", "en"] = "en",
                  session: Session = Depends(get_session),
                  domain: DomainConfig = Depends(get_domain)) -> dict:
    from app.insights.why import why_card

    g = _load(session, gid)
    cm = getattr(request.app.state, "case_memory", None)
    return why_card(g, domain, cm, lang)


@router.post("/{gid}/copilot-reply")
def grievance_copilot(gid: str, request: Request, me: Officer = Depends(require_officer),
                      session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    from app.insights.why import copilot_reply

    g = _mine(session, gid, me)
    return copilot_reply(g, domain, request.app.state.llm)


class VerifyIn(CitizenIn):
    otp: str = Field(pattern=r"^\d{4,10}$")


class ConfirmIn(CitizenIn):
    verified: str | None = Field(default=None, max_length=300)  # the pass that `/confirm/verify` gave


class AnswersIn(CitizenIn):
    answers: dict[str, StrictBool | StrictInt | StrictStr] = Field(min_length=1, max_length=50)


@router.post("/{gid}/answers")
def answer(gid: str, body: AnswersIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The citizen adds what a newer policy asks about an open case. Only open questions are taken; everything already
    given stays as it is."""
    g = _load(session, gid)
    who = _citizen(g, body, request)
    asked = _open_questions(g, domain)
    if not asked:
        raise HTTPException(409, "nothing is asked about this case")
    got = {name: questions.clean(domain.fields[name], value) for name, value in body.answers.items() if name in asked}
    refused = [name for name in body.answers if got.get(name) is None]
    if refused:
        raise HTTPException(422, {"code": "answers", "message": "some answers are not valid", "fields": refused})
    # added by the database itself, so that answers sent at the same moment from another phone are kept too
    g.answers_json = func.json_patch(func.coalesce(Grievance.answers_json, "{}"), json.dumps(got, ensure_ascii=False))
    session.add(g)
    names = ", ".join(domain.fields[n].prompt for n in got)
    session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="CITIZEN", user_id=who, note=f"added: {names}"))
    log_human(session, who, "citizen", g.id, "CITIZEN_ANSWERED", ", ".join(got))  # which questions, not what was said
    if g.officer_id:
        Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{g.officer_id}", template="citizen_answered",
                                                    body=f"The citizen added details to {g.id}: {names}.", grievance_id=g.id, tier=(g.priority or "LOW").title()))
    session.commit()
    trigger_notify(request, g.id)
    return {"grievance_id": g.id, "questions": questions.show(domain, _open_questions(g, domain))}


def _closing_phone(g: Grievance, body: CitizenIn, request: Request) -> str | None:
    """The number that must prove itself before the citizen approves or refuses the work; None when login codes are not set
    up. An ordinary case takes only the number it was filed with. A confidential case stores no number, so its private code
    (already checked) says whose it is and any number of theirs gets the code. The demo login has no number of its own, so
    whoever tries the demo verifies with theirs."""
    from app.api.auth import DEMO_CITIZEN

    st = request.app.state
    if st.verifier is None:
        return None
    phone = normalise_phone(body.phone or "")
    if len(phone) != 10 or phone[0] not in "6789":
        raise HTTPException(422, "phone must be a 10-digit Indian mobile number")
    demo = st.settings.demo_mode and g.citizen_hmac == hmac_identity(DEMO_CITIZEN, st.settings.hmac_secret)
    if g.citizen_hmac and not demo and hmac_identity(phone, st.settings.hmac_secret) != g.citizen_hmac:
        raise HTTPException(403, "phone number or case code does not match this grievance")
    return phone


def _must_be_verified(g: Grievance, body: ConfirmIn | DisputeIn, request: Request) -> bool:
    """Approving and refusing both need a phone that was just verified. False when login codes are not set up here."""
    from app.citizen_auth import closing_pass_ok

    if request.app.state.verifier is None:
        return False
    if not closing_pass_ok(body.verified, g.id, request.app.state.settings.hmac_secret):
        raise HTTPException(428, "verify your phone with the code sent to it first")
    return True


def _first_only(session: Session, g: Grievance, body: CitizenIn, request: Request) -> None:
    """Approving and refusing the work is for the citizen who reported it first, never for one who follows."""
    st = request.app.state.settings
    for who in (maybe_citizen(request), hmac_identity(body.phone, st.hmac_secret) if body.phone else None):
        if who and who != g.citizen_hmac and same_problem.follower_of(session, g.id, who):
            raise HTTPException(403, {"code": "first_citizen_only", "message": "only the citizen who reported this first can approve or refuse the work; you can say that it is still a problem at your place"})


def _closable(session: Session, g: Grievance) -> None:
    tasks.require_done(session, g.id)
    if g.status != GrievanceStatus.PROVISIONALLY_CLOSED:
        raise HTTPException(409, f"case is {g.status}; only a provisional closure can be confirmed")


@router.post("/{gid}/confirm/code", status_code=202)
def confirm_code(gid: str, body: CitizenIn, request: Request, session: Session = Depends(get_session)) -> dict:
    """Text the citizen the code they verify themselves with. `needed` is false when this server cannot send codes."""
    from app.api.auth import text_code

    g = _load(session, gid)
    _first_only(session, g, body, request)
    _citizen(g, body, request)
    _claimed(session, g, (request.app.state.domain, _now(request)))
    phone = _closing_phone(g, body, request)
    if phone:
        text_code(request, phone)
    return {"needed": phone is not None}


@router.post("/{gid}/confirm/verify")
def confirm_verify(gid: str, body: VerifyIn, request: Request, session: Session = Depends(get_session)) -> dict:
    """The right code gives a pass for this case, for half an hour; with it the citizen approves or refuses the work."""
    from app.api.auth import check_code
    from app.citizen_auth import make_closing_pass

    g = _load(session, gid)
    _first_only(session, g, body, request)
    who = _citizen(g, body, request)
    _claimed(session, g, (request.app.state.domain, _now(request)))
    phone = _closing_phone(g, body, request)
    if phone is None:
        raise HTTPException(503, "login codes are not set up")
    check_code(request, phone, body.otp)
    log_human(session, who, "citizen", gid, "CITIZEN_VERIFIED", None)
    session.commit()
    return {"verified": make_closing_pass(gid, request.app.state.settings.hmac_secret)}


def _claimed(session: Session, g: Grievance, linked: tuple[DomainConfig, datetime] | None = None) -> None:
    """There is a reported repair to approve or refuse."""
    from app.core.closure_flow import open_closure_items

    if linked and same_problem.may_reopen_linked(linked[0], g, linked[1]):
        return
    if g.status != GrievanceStatus.PROVISIONALLY_CLOSED and not (g.status == GrievanceStatus.IN_PROGRESS and open_closure_items(session, g)):
        raise HTTPException(409, f"case is {g.status}; there is no claimed closure to answer")


@router.post("/{gid}/confirm")
def confirm(gid: str, body: ConfirmIn, request: Request, later: BackgroundTasks, session: Session = Depends(get_session),
            domain: DomainConfig = Depends(get_domain)) -> dict:
    """A verified citizen approves the work -> CLOSED, and the final report goes out."""
    from app.core import verification as ver
    from app.core.closure_flow import status_event
    from app.jobs.watchdog import escalation_target
    from app.notify.case_report import send_due

    g = _load(session, gid)
    _first_only(session, g, body, request)
    who = _citizen(g, body, request)
    if g.status == GrievanceStatus.CLOSED:
        cyc = ver.latest_cycle(session, g.id)
        return {"grievance_id": g.id, "status": g.status, "idempotent": True,
                "verification_state": cyc.state if cyc else None}
    _closable(session, g)
    phone = _must_be_verified(g, body, request)
    feedback = redact(body.feedback).text if body.feedback else "no feedback"
    how = "phone code checked" if phone else "no phone code asked"
    now = _now(request)

    def work(record) -> bool:
        case = session.get(Grievance, gid)
        cycle, _ = ver.record_citizen_answer(session, domain, case, "ACCEPTED", who, feedback, now=now)  # holds the case
        if case.status == GrievanceStatus.CLOSED:
            return False
        _closable(session, case)  # somebody may have reopened it at this moment
        if cycle is not None and cycle.state != CycleState.CITIZEN_CONFIRMED:
            raise HTTPException(409, "this repair was already decided")
        status_event(session, case, GrievanceStatus.CLOSED, "CITIZEN", who, f"citizen confirmed ({feedback}; {how})")
        case.closed_at = now
        session.add(case)
        announce(session, domain, case, "closed", now=now, record=record)
        same_problem.close_linked(session, domain, case, who, now, record)
        Notifier.mock(session).send(OutgoingMessage(  # the full report itself goes out by email: app/notify/case_report.py
            channel="email", recipient_ref=escalation_target(domain, case)[2], template="final_report", grievance_id=gid, tier=(case.priority or "LOW").title(),
            body=f"Final report of {gid}: {case.officer_id} reported the work as done and the citizen approved it. The case is closed."))
        record(HumanRecord(actor="HUMAN", user_id=who, timestamp=datetime.now(timezone.utc), tool="citizen", record_id=gid, decision="CITIZEN_CONFIRM", note=f"{feedback}; {how}"))
        return True

    chain.in_one(session, work)
    g, cyc = _load(session, gid), ver.latest_cycle(session, gid)
    trigger_notify(request, g.id)
    later.add_task(send_due, request.app)
    return {"grievance_id": g.id, "status": g.status,
            "verification_state": cyc.state if cyc else None}


@router.post("/{gid}/dispute")
def dispute(gid: str, body: DisputeIn, request: Request, session: Session = Depends(get_session),
            domain: DomainConfig = Depends(get_domain)) -> dict:
    """A verified citizen refuses a claimed closure (provisional, or pending the supervisor's verification) -> automatic reopen."""
    from app.core import verification as ver
    from app.core.closure_flow import reopen

    g = _load(session, gid)
    _first_only(session, g, body, request)
    who = _citizen(g, body, request)
    _claimed(session, g, (domain, _now(request)))
    _must_be_verified(g, body, request)
    reason = redact(body.reason).text
    now = _now(request)
    if not reopen(
        session, g, domain, who, "CITIZEN", f"citizen dispute: {reason}",
        tool="citizen", decision="DISPUTE_REOPEN", reason=reason, now=now, disputed=True,
        also=(lambda: _on_its_own(session, g)) if g.closed_with else lambda: ver.record_citizen_answer(session, domain, g, "REJECTED", who, reason, now=now),
    ):
        raise HTTPException(409, "this closure was already answered")
    settle(request.app.state.rules, session, g, g.policy_version or 1)  # finished cases are not touched by an update; this one is open again
    trigger_notify(request, g.id)
    return {"grievance_id": g.id, "status": g.status, "officer_id": g.officer_id, "priority": g.priority,
            "due_at": g.due_at, "rework_due_at": g.rework_due_at}


def _on_its_own(session: Session, g: Grievance) -> None:
    """Closed with its main case, but not solved at this citizen's place: from now on it is closed only by itself."""
    g.closed_with, g.link_kind = None, "still"
    session.add(g)


REMIND_EVERY = timedelta(hours=24)


@router.post("/{gid}/remind", status_code=201)
def remind(gid: str, body: CitizenIn, request: Request, session: Session = Depends(get_session)) -> dict:
    """The citizen asks about an open case: its officer is told and supervisors see an alert. Once a day per case.
    Nothing about the case changes; deadlines and escalation stay with the watchdog."""
    g = _load(session, gid)
    who = _citizen(g, body, request)
    if g.status in (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        raise HTTPException(409, f"case is {g.status}; there is nothing to be reminded of")
    clock = getattr(request.app.state, "clock", None)
    now = clock.now() if clock else datetime.now(timezone.utc)
    last = session.exec(select(Alert).where(Alert.grievance_id == g.id, Alert.kind == "citizen_reminder")
                        .order_by(Alert.id.desc())).first()
    if last is not None:
        at = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=timezone.utc)
        if now - at < REMIND_EVERY:
            raise HTTPException(429, "a reminder was already sent in the last 24 hours")
    tier = (g.priority or "LOW").title()
    text = f"The citizen asks about {g.id} ({g.status}, {rework.words(g)})."
    session.add(Alert(kind="citizen_reminder", grievance_id=g.id, checkpoint=None, tier=tier, message=text, created_at=now))
    Notifier.mock(session).send(OutgoingMessage(
        channel="email", recipient_ref=f"officer:{g.officer_id}" if g.officer_id else f"department:{g.department_id}:supervisor",
        template="citizen_reminder", body=text, grievance_id=g.id, tier=tier))
    log_human(session, who, "citizen", g.id, "CITIZEN_REMINDER")
    session.commit()
    trigger_notify(request, g.id)
    return {"grievance_id": g.id, "sent": True}
