"""Extension 04 API: reported repairs, their evidence, inspections on the spot and the supervisor's queue."""
import hashlib
import hmac
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from app.api.deps import (
    get_domain,
    get_session,
    is_supervisor,
    maybe_citizen,
    maybe_officer,
    require_officer,
    require_supervisor,
)
from app.api.grievances import can_see
from app.core import citizen_photos, same_problem
from app.core import verification as ver
from app.core.closure_flow import verify_citizen
from app.core.models.evidence import MAX_BYTES, find_file
from app.core.tasks import TaskError
from app.db.models import CitizenPhoto, CycleState, DepartmentTask, Evidence, FieldVerification, Grievance, GrievanceStatus, VerificationCycle
from app.domain.models import DomainConfig, Officer
from app.evidence import metadata
from app.ledger import chain
from app.notify.case_report import send_due
from app.notify.graph import trigger_notify
from app.privacy.redact import redact
from app.rules.activate import settle

router = APIRouter(tags=["verification"])
LINK_SECONDS = 15 * 60
MAX_FILES = 10


def _now(request: Request) -> datetime:
    clock = getattr(request.app.state, "clock", None)
    return clock.now() if clock else datetime.now(timezone.utc)


def _load(session: Session, gid: str) -> Grievance:
    g = session.get(Grievance, gid)
    if g is None:
        raise HTTPException(404, "grievance not found")
    return g


def _root(request: Request):
    settings = request.app.state.settings
    return settings.evidence_dir or settings.repo_root / "data" / "evidence"


def _signature(request: Request, kind: str, ref: str, until: int) -> str:
    return hmac.new(request.app.state.settings.hmac_secret.encode(), f"photo|{kind}|{ref}|{until}".encode(), hashlib.sha256).hexdigest()


def _linker(request: Request):
    """Addresses that open one photo for a short time: neither a browser nor a phone sends a login with a picture."""
    until = int(_now(request).timestamp()) + LINK_SECONDS
    return lambda kind, ref: f"/api/verification/photo/{kind}/{ref}?until={until}&sig={_signature(request, kind, str(ref), until)}"


class _Note(BaseModel):
    note: str = Field(default="", max_length=1000)

    @field_validator("note")
    @classmethod
    def _masked(cls, v: str) -> str:
        """People write phone numbers and names into notes; they are masked before anything is stored (RULE-6)."""
        return redact(v.strip()).text


class FieldAssignIn(_Note):
    officer_id: str = Field(min_length=1)


class DecideIn(_Note):
    decision: str = Field(pattern="^(approve|reject|request_more_evidence)$")


class ProofIn(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    case_token: str | None = Field(default=None, max_length=100)


def _for_citizen(session: Session, domain: DomainConfig, g: Grievance, request: Request, proof: ProofIn) -> dict:
    if verify_citizen(g, proof.phone, proof.case_token, request.app.state.settings.hmac_secret, identity=maybe_citizen(request)) is None:
        raise HTTPException(403, "phone number or case code does not match this grievance")
    return ver.verification_view(session, domain, g, for_citizen=True, link=_linker(request))


@router.get("/api/grievances/{gid}/verification")
def get_verification(gid: str, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Everything about the reported repairs for whoever may read the case; for its logged-in citizen the part that concerns them."""
    g = _load(session, gid)
    me = maybe_officer(request)
    if me is None:
        return _for_citizen(session, domain, g, request, ProofIn())
    if not can_see(g, me) and not ver.is_inspector(session, gid, me.officer_id):
        raise HTTPException(403, "not permitted to view this grievance")
    cycle = ver.latest_cycle(session, gid)
    can = ver.allowed(session, g, cycle, me.officer_id, is_supervisor(me))
    fit = [o for o in domain.officers.values() if ver.may_inspect(domain, g, cycle, o.officer_id) is None] if "inspect" in can else []
    view = ver.verification_view(session, domain, g, link=_linker(request))
    return {**view, "can": can, "inspectors": [{"officer_id": o.officer_id, "name": o.name, "department_id": o.department_id}
                                               for o in sorted(fit, key=lambda o: o.officer_id)]}


@router.post("/api/grievances/{gid}/verification")
def citizen_verification(gid: str, body: ProofIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The same for a citizen who proves with a phone number or case code. In the body: addresses end up in logs."""
    return _for_citizen(session, domain, _load(session, gid), request, body)


@router.get("/api/verification/photo/{kind}/{ref}")
def photo(kind: str, ref: str, until: int, sig: str, request: Request, session: Session = Depends(get_session)) -> Response:
    """One picture without its hidden details, for whoever was given the address a moment ago."""
    if until < _now(request).timestamp() or not hmac.compare_digest(sig.encode(), _signature(request, kind, ref, until).encode()):
        raise HTTPException(403, "this link is not valid any more")
    row = session.get(Evidence, int(ref)) if kind == "e" and ref.isdigit() else session.get(CitizenPhoto, ref) if kind == "c" else None
    path = None if row is None else find_file(_root(request), row.grievance_id, row.sha256) if kind == "e" else citizen_photos.path_of(_root(request), row.id)
    data = citizen_photos.without_details(path.read_bytes()) if path is not None and path.exists() else None
    if data is None:
        raise HTTPException(404, "photo not found")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})


@router.post("/api/grievances/{gid}/verification/field", status_code=201)
def assign_field(gid: str, body: FieldAssignIn, request: Request, supervisor: str = Depends(require_supervisor), session: Session = Depends(get_session),
                 domain: DomainConfig = Depends(get_domain)) -> dict:
    _load(session, gid)

    def work(record) -> dict:
        fv = ver.assign_field_verification(session, domain, _load(session, gid), body.officer_id, supervisor, body.note, now=_now(request), record=record)
        return {"task_id": fv.task_id, "cycle_id": fv.cycle_id, "grievance_id": gid, "assigned_by": supervisor, "assigned_at": fv.assigned_at}

    try:
        out = chain.in_one(session, work)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    trigger_notify(request, gid)
    return out


@router.post("/api/grievances/{gid}/verification/field/{task_id}/outcome")
async def record_outcome(gid: str, task_id: str, request: Request, outcome: str = Form(pattern="^(RESOLVED|NOT_RESOLVED|INCONCLUSIVE)$"),
                         note: str = Form(min_length=5, max_length=2000), files: list[UploadFile] = File(default=[]), officer: Officer = Depends(require_officer),
                         session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    _load(session, gid)
    fv, task = session.get(FieldVerification, task_id), session.get(DepartmentTask, task_id)
    if fv is None or task is None or fv.grievance_id != gid:
        raise HTTPException(404, "field verification task not found")
    if task.officer_id != officer.officer_id:
        raise HTTPException(403, "only the department or person who was sent can say what was found")
    said = redact(note.strip()).text
    if len(said) < 5:
        raise HTTPException(422, "write what you found")
    if len(files) > MAX_FILES:
        raise HTTPException(422, f"at most {MAX_FILES} photos")
    blobs: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "evidence file too large")
        if data:
            if metadata.media_type(data) is None:
                raise HTTPException(415, "unsupported evidence file type")
            blobs.append((f.filename or "", data))

    def work(record) -> dict:
        done = ver.record_field_outcome(session, domain, _root(request), _load(session, gid), task_id, outcome, said, officer.officer_id, blobs, now=_now(request), record=record)
        return {"task_id": task_id, "grievance_id": gid, "outcome": done.outcome, "note": done.note, "recorded_by": done.recorded_by, "recorded_at": done.recorded_at}

    try:
        return chain.in_one(session, work)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/api/grievances/{gid}/verification/decide")
def decide_verification(gid: str, body: DecideIn, request: Request, later: BackgroundTasks, supervisor: str = Depends(require_supervisor),
                        session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    if len(body.note) < 5:
        raise HTTPException(422, "write the reason for your decision")
    g, now = _load(session, gid), _now(request)
    try:
        if body.decision == "reject":  # reopening is one transaction by itself
            ver.supervisor_decide(session, domain, g, "reject", supervisor, body.note, now=now)
        else:
            chain.in_one(session, lambda record: ver.supervisor_decide(session, domain, _load(session, gid), body.decision, supervisor, body.note, now=now, record=record))
    except TaskError as e:
        raise HTTPException(e.status, e.detail) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    g = _load(session, gid)
    if g.status != GrievanceStatus.CLOSED:  # open again: perhaps under a newer policy
        settle(request.app.state.rules, session, g, g.policy_version or 1)
    trigger_notify(request, gid)
    if g.status == GrievanceStatus.CLOSED:
        later.add_task(send_due, request.app)
    cycle = ver.latest_cycle(session, gid)
    return {"grievance_id": gid, "status": g.status, "cycle_id": cycle.id, "cycle_state": cycle.state, "due_at": g.due_at, "rework_due_at": g.rework_due_at}


BY_STATE = {CycleState.FIELD_VERIFICATION: "pending_field", CycleState.CITIZEN_UNRESPONSIVE: "unresponsive", CycleState.MORE_EVIDENCE_NEEDED: "more_evidence",
            CycleState.AWAITING_CITIZEN_CONFIRMATION: "awaiting_citizen"}
BY_RESULT = {"FLAGGED": "flagged", "INSUFFICIENT_EVIDENCE": "insufficient"}


@router.get("/api/verification/queue")
def verification_queue(supervisor: str = Depends(require_supervisor), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Every case with a reported repair that is not settled, in one group each: by what it waits for, else by what the
    evidence check found. `disputed`: the citizen or a supervisor refused the repair and the rework is under way."""
    names = ("disputed", "flagged", "insufficient", "pending_field", "unresponsive", "verification_required", "more_evidence", "awaiting_citizen")
    buckets: dict[str, list[dict]] = {n: [] for n in names}
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"submitted": 0, "confirmed": 0, "rejected": 0, "flagged": 0})
    newest: set[str] = set()
    rows = session.exec(select(VerificationCycle, Grievance).join(Grievance, Grievance.id == VerificationCycle.grievance_id).where(Grievance.domain == domain.name)
                        .order_by(VerificationCycle.number.desc(), VerificationCycle.id.desc())).all()
    for c, g in rows:
        if c.officer_id:
            st = stats[c.officer_id]
            st["submitted"] += 1
            st["flagged"] += c.result == "FLAGGED"
            st["confirmed"] += c.state in (CycleState.CITIZEN_CONFIRMED, CycleState.SUPERVISOR_APPROVED)
            st["rejected"] += c.state in (CycleState.CITIZEN_REJECTED, CycleState.SUPERVISOR_REJECTED)
        if g.id in newest:
            continue
        newest.add(g.id)
        if g.status == GrievanceStatus.CLOSED:
            continue
        ended = c.state in ver.ENDED_CYCLE_STATES
        name = "disputed" if ended else BY_STATE.get(c.state) or BY_RESULT.get(c.result) or "verification_required"
        can = [] if ended else ver.allowed(session, g, c, supervisor, True)
        buckets[name].append({"cycle_id": c.id, "grievance_id": g.id, "number": c.number, "state": c.state, "result": c.result, "officer_id": c.officer_id,
                              "priority": g.priority, "sensitive": bool(g.sensitive or g.identity_hiding), "opened_at": c.opened_at, "reminders_sent": c.reminders_sent,
                              "can": can, "can_decide": bool(set(can) & {"approve", "reject"})})
    return {**{k: same_problem.with_people(session, v) for k, v in buckets.items()}, "officer_stats": [{"officer_id": o, **v} for o, v in sorted(stats.items())], "label": "recommendation"}
