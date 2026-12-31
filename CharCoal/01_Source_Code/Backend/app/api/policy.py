"""Policy updates while the app runs: look at what is in force, check an update, apply it, and read the history.
Supervisors only; who did what comes from the login."""
import json
from datetime import timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlmodel import Session, select

from app.api.deps import get_session, require_supervisor
from app.core.rework import days_for
from app.api.human import log_human
from app.db.models import Grievance, PolicyAttempt, PolicyChange, PolicyVersion
from app.domain.models import DomainConfig
from app.notify.graph import trigger_notify
from app.rules.activate import Refused, activate, preview
from app.rules.bundle import FILES, MASTER, MAX_FILE_BYTES, BadUpdate, Issue

router = APIRouter(prefix="/api/admin/policy", tags=["policy"], dependencies=[Depends(require_supervisor)])
MAX_VERSION = 9999


def _utc(t):
    return t if t is None or t.tzinfo else t.replace(tzinfo=timezone.utc)


def _supplied(domain: DomainConfig) -> dict[str, tuple[int, dict]]:
    """Updates lying ready in the domain's folder: V2, V3, ..., and each broken example as its version with that one
    file replaced. Names come from this listing, never from a request."""
    root, out = domain.policy_updates, {}
    if root is None or not root.is_dir():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir() and p.name[:1] == "V" and p.name[1:].isdigit()):
        if all((d / f).is_file() for f in FILES):
            out[d.name] = (int(d.name[1:]), {f: d / f for f in FILES})
    for d in sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("invalid_V")):
        whole = out.get(d.name.removeprefix("invalid_"))
        for f in sorted(d.glob("*.csv")) if whole else ():
            out[f"{d.name}/{f.name}"] = (whole[0], {**whole[1], MASTER: f})
    return out


async def _update(request: Request, version: int | None, supplied: str | None, files: list[UploadFile]) -> tuple[int, dict[str, bytes]]:
    if supplied:
        found = _supplied(request.app.state.rules.current()).get(supplied)
        if found is None:
            raise HTTPException(404, "there is no supplied update of that name")
        return found[0], {name: p.read_bytes() for name, p in found[1].items()}
    if version is None or not 2 <= version <= MAX_VERSION:
        raise HTTPException(422, "say which version this update is, from 2 on")
    out = {}
    for f in files[:len(FILES) + 1]:
        name = (f.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if name not in FILES:
            raise HTTPException(422, f"unexpected file {name[:60]!r}; an update is made of {', '.join(FILES)}")
        out[name] = await f.read(MAX_FILE_BYTES + 1)
    return version, out


@router.get("")
def overview(request: Request, session: Session = Depends(get_session)) -> dict:
    store = request.app.state.rules
    now = store.current()
    versions = session.exec(select(PolicyVersion).where(PolicyVersion.domain == now.name).order_by(PolicyVersion.version.desc())).all()
    tries = session.exec(select(PolicyAttempt).where(PolicyAttempt.domain == now.name).order_by(PolicyAttempt.id.desc()).limit(50)).all()
    applied = {v.version for v in versions}
    return {
        "domain": now.name, "active": now.policy_version, "next": now.policy_version + 1,
        "counts": {"categories": len(now.categories), "departments": len(now.departments), "local_rules": len(now.local_rules), "fields": len(now.fields)},
        "versions": [{"version": v.version, "applied_by": v.applied_by, "applied_at": _utc(v.applied_at), "digest": v.digest[:12],
                      "summary": json.loads(v.summary_json), "active": v.version == now.policy_version} for v in versions],
        "attempts": [{"id": a.id, "version": a.version, "result": a.result, "problems": json.loads(a.detail_json), "by": a.by, "at": _utc(a.at)} for a in tries],
        "supplied": [{"name": n, "version": v, "applied": v in applied and "/" not in n, "broken_example": "/" in n} for n, (v, _) in _supplied(now).items()],
        "cache": {"kind": store.cache.kind, "reloads": store.reloads, **store.cache.counts}}


@router.get("/versions/{version}")
def version_detail(version: int, request: Request, session: Session = Depends(get_session)) -> dict:
    """One version, whole: also the ones that are no longer in force."""
    store = request.app.state.rules
    row = session.get(PolicyVersion, (store.current().name, version))
    if row is None:
        raise HTTPException(404, "that version was never applied")
    d = store.load(version, row.digest)
    changes = session.exec(select(PolicyChange).where(PolicyChange.version == version).order_by(PolicyChange.grievance_id).limit(500)).all()
    here = set(session.exec(select(Grievance.id).where(Grievance.domain == d.name, Grievance.id.in_([c.grievance_id for c in changes]))).all()) if changes else set()
    return {
        "version": version, "applied_by": row.applied_by, "applied_at": _utc(row.applied_at), "digest": row.digest,
        "categories": [{"category_id": c.category_id, "name": f"{c.category} / {c.subcategory}", "department": d.departments[c.responsible_department_id].department_name,
                        "sla_days": c.sla_days, "required_fields": c.required_fields, "protected": c.sensitive or c.identity_hiding,
                        "evidence_mode": c.evidence_mode, "escalation_hours": c.escalation_hours, "rework_sla_days": days_for(d, c)} for c in sorted(d.categories.values(), key=lambda c: c.category_id)],
        "local_rules": [{"category_id": c, "taluka": t, "department": d.departments[r.department_id].department_name, "sla_days": r.sla_days,
                         "require_review": r.require_review} for (c, t), r in sorted(d.local_rules.items())],
        "fields": [f.model_dump() for f in d.fields.values()],
        "case_changes": [{"grievance_id": c.grievance_id, "department": [c.old_department_id, c.new_department_id], "officer": [c.old_officer_id, c.new_officer_id],
                          "due_at": [_utc(c.old_due_at), _utc(c.new_due_at)], "asks": json.loads(c.asks_json), "by": c.by, "at": _utc(c.at)}
                         for c in changes if c.grievance_id in here]}


def _problems(e: BadUpdate | Refused) -> list[dict]:
    return [i.model_dump() for i in e.issues]


@router.post("/preview")
async def check(request: Request, version: int | None = Form(None), supplied: str | None = Form(None), files: list[UploadFile] = File(default=[]),
                session: Session = Depends(get_session)) -> dict:
    """Check an update and show what it would change. Changes nothing."""
    v, content = await _update(request, version, supplied, files)
    try:
        return await run_in_threadpool(preview, request.app.state.rules, session, v, content)  # long work: others are answered meanwhile
    except (BadUpdate, Refused) as e:
        return {"result": "rejected", "version": v, "active": request.app.state.rules.current().policy_version, "problems": _problems(e)}


@router.post("/apply")
async def apply(request: Request, version: int | None = Form(None), supplied: str | None = Form(None), files: list[UploadFile] = File(default=[]),
                user: str = Depends(require_supervisor), session: Session = Depends(get_session)) -> dict:
    """Put an update into force: all of it, or none of it."""
    v, content = await _update(request, version, supplied, files)
    return await run_in_threadpool(_apply, request, session, user, v, content)


def _apply(request: Request, session: Session, user: str, v: int, content: dict[str, bytes]) -> dict:
    store = request.app.state.rules
    name = store.current().name
    try:
        out = activate(store, session, v, content, user)
    except (BadUpdate, Refused) as e:
        problems = _problems(e)
        session.add(PolicyAttempt(domain=name, version=v, result="rejected", detail_json=json.dumps(problems), by=user))
        log_human(session, user, "policy_update", f"policy:{name}:V{v}", "POLICY_REJECTED", f"{len(problems)} problem(s); first: {problems[0]['message']}")
        session.commit()
        raise HTTPException(422, {"code": "rejected", "message": f"V{v} was not applied; V{store.current().policy_version} stays in force", "problems": problems,
                                  "active": store.current().policy_version}) from e
    if out["result"] == "duplicate":
        session.add(PolicyAttempt(domain=name, version=v, result="duplicate", digest=out["digest"], by=user,
                                  detail_json=json.dumps([Issue(file="update", message=f"V{v} was already applied; nothing was done").model_dump()])))
        log_human(session, user, "policy_update", f"policy:{name}:V{v}", "POLICY_DUPLICATE", "already applied; nothing was done")
        session.commit()
        return out
    for gid in out.pop("touched"):
        trigger_notify(request, gid)
    return out
