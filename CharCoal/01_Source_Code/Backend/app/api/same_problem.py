"""One case for one problem: what citizens add to it, joining it, a case of one's own beside it, and area incidents
(app/core/same_problem.py)."""
import json
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, PrivateAttr, field_validator
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.agents.i18n import t
from app.agents.nodes.intake import DraftOut, _check_emergency
from app.api import emergency as emergency_api
from app.api.deps import get_domain, get_session, is_supervisor, maybe_citizen, require_officer, require_supervisor
from app.api.grievances import _load, _now, next_grievance_id
from app.api.human import log_human
from app.core import citizen_photos, first_response, processing, same_problem
from app.core.closure_flow import open_closure_items, verify_citizen
from app.core.models.duplicates import fingerprint
from app.db.models import Alert, Draft, Grievance, GrievanceStatus, StatusEvent
from app.domain.models import DomainConfig, Officer
from app.ledger import chain
from app.notify import emergency
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.privacy.identity import hmac_identity, normalise_phone
from app.privacy.redact import redact

router = APIRouter(prefix="/api", tags=["same problem"])
Lang = Literal["mr", "hi", "en"]


class PersonIn(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    language: Lang | None = None
    _who: str | None = PrivateAttr(default=None)  # set by our own phone line, never by a request

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if len(normalise_phone(v)) != 10:
            raise ValueError("phone must be a 10-digit Indian mobile number (optionally +91 or 0)")
        return v


class UpdateIn(PersonIn):
    case_token: str | None = Field(default=None, max_length=100)
    kind: Literal["details", "urgent"] = "details"
    reason: Literal["danger", "worse", "near_site", "other"] | None = None
    text: str = Field(default="", max_length=2000)
    session_id: str | None = Field(default=None, max_length=100)  # of the photos sent with it


class JoinIn(PersonIn):
    text: str = Field(default="", max_length=2000)
    draft_id: str | None = Field(default=None, max_length=100)  # what the citizen had already said
    session_id: str | None = Field(default=None, max_length=100)


class ReplyIn(BaseModel):
    text: str = Field(min_length=5, max_length=1000)


class AreaIn(BaseModel):
    grievance_id: str = Field(max_length=20)
    title: str = Field(min_length=3, max_length=100)
    radius_m: int = Field(ge=100, le=100_000)


class NearIn(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    taluka: str | None = Field(default=None, max_length=100)
    language: Lang = "en"


def _known(body: PersonIn, request: Request) -> str | None:
    return body._who or maybe_citizen(request) or (hmac_identity(body.phone, request.app.state.settings.hmac_secret) if body.phone else None)


def _identity(body: PersonIn, request: Request) -> str:
    who = _known(body, request)
    if who is None:
        raise HTTPException(422, "a phone number is needed, so that you can be told about the work")
    return who


def _own_draft(session: Session, body: JoinIn, again: str | None = None) -> Draft | None:
    """The draft these words come from. It belongs to whoever knows its session as well."""
    if not body.draft_id:
        return None
    row = session.get(Draft, body.draft_id)
    if row is None or row.session_id != body.session_id:
        raise HTTPException(404, "draft not found")
    if row.confirmed and row.grievance_id == again:
        return None  # tapped twice, or the first answer got lost on the way: the words are on the case already
    if row.confirmed:
        raise HTTPException(409, {"detail": "draft already submitted", "grievance_id": row.grievance_id})
    return row


def _call_for_help(request: Request, session: Session, domain: DomainConfig, g: Grievance, text: str) -> bool:
    """Danger to life: the services hear of it before anything else, whatever limit there is."""
    if emergency.is_emergency(text):
        emergency_api.send(request, session, domain, f"case:{g.id}", emergency.Report(words=redact(text).text, taluka=g.taluka), "danger to life in what a citizen added")
        return True
    return _check_emergency(text)


@router.post("/grievances/{gid}/updates", status_code=201)
def add(gid: str, body: UpdateIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The citizen adds details or a photo to their case, or says that it has become urgent. Never a second case."""
    st, g = request.app.state.settings, _load(session, gid)
    logged = maybe_citizen(request)
    who, f = verify_citizen(g, body.phone, body.case_token, st.hmac_secret, logged), None
    if who is None and same_problem.takes_part(g):
        for h in (logged, hmac_identity(body.phone, st.hmac_secret) if body.phone else None):
            if f := same_problem.follower_of(session, gid, h):
                who = same_problem.ref(h)
                break
    if who is None:
        raise HTTPException(403, "phone number or case code does not match this grievance")
    text = body.text.strip()
    waiting = bool(body.session_id and citizen_photos._unsent(session, body.session_id))
    if body.kind == "urgent" and body.reason is None:
        raise HTTPException(422, "say why it is urgent")
    if not text and not waiting and body.kind == "details":
        raise HTTPException(422, "write something or add a photo")
    danger = bool(text) and _call_for_help(request, session, domain, g, text)
    lang, now, photos, fid = body.language or (f.language if f else g.language), _now(request), [], f.id if f else None

    def also(_) -> None:
        photos[:] = citizen_photos.attach(session, body.session_id, session.get(Grievance, gid)) if waiting else []

    done = same_problem.add_update(session, domain, gid, who, fid, body.kind, redact(text).text, lang, now, reason=body.reason,
                                   emergency=danger or body.reason == "danger", also=also)
    if photos:
        session.get(same_problem.CitizenUpdate, done["id"]).photos_json = json.dumps(photos)
        session.commit()
    trigger_notify(request, gid)
    return {**done, "banner": t("emergency_banner", lang) if done["emergency"] else None}


@router.post("/grievances/{gid}/updates/{uid}/reply")
def reply(gid: str, uid: int, body: ReplyIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain)) -> dict:
    g = _load(session, gid)
    if not is_supervisor(me) and me.officer_id != g.officer_id:
        raise HTTPException(403, "the department that has the case answers the citizen")
    out = same_problem.answer_update(session, domain, gid, uid, me.officer_id, redact(body.text.strip()).text, _now(request))
    trigger_notify(request, gid)
    return out


@router.post("/grievances/{gid}/join", status_code=201)
def join(gid: str, body: JoinIn, request: Request, response: Response, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """One tap: the citizen has the same problem and follows this case. No complaint is made and no model is asked."""
    _load(session, gid)
    who, row = _identity(body, request), _own_draft(session, body, again=gid)
    d = DraftOut(**json.loads(row.payload_json)) if row else None
    if d and d.shield:
        raise HTTPException(409, "this complaint is confidential and stays apart")
    lang = body.language or (d.language if d else "en")
    said = " ".join(x for x in (d.raw_text if d else "", body.text.strip()) if x)
    if said and body.text and emergency.is_emergency(body.text):  # the draft's own words were checked when they were written
        _call_for_help(request, session, domain, session.get(Grievance, gid), body.text)
    draft_id, photo_session = (row.id if row else None), body.session_id

    def also(_record, g: Grievance, _f) -> None:
        if draft_id:
            mine = session.get(Draft, draft_id)
            mine.confirmed, mine.grievance_id = True, g.id
            session.add(mine)
        if photo_session:
            citizen_photos.attach(session, photo_session, g)

    now = _now(request)
    g, f, new = same_problem.join(session, domain, gid, who, lang, redact(said).text or None, now, also=also)
    if f is None and said:  # it is their own case: nothing they say is lost
        same_problem.add_update(session, domain, g.id, same_problem.ref(who), None, "details", redact(said).text, lang, now)
    trigger_notify(request, g.id)
    if not new:
        response.status_code = 200
    return {"joined": new, "first": f is None, "text": t("same_added" if f is None else "follower_joined", lang, grievance_id=g.id),
            **same_problem.card(session, domain, session.get(Grievance, g.id), lang)}


def _own_case(request: Request, session: Session, domain: DomainConfig, main: Grievance, who: str | None, kind: str, body: JoinIn, fallback: str) -> tuple[Grievance, bool]:
    """A case of the citizen's own beside the main case: the same problem, but this one is about them. Asked twice: once."""
    now, row, main_id = _now(request), _own_draft(session, body), main.id
    d = DraftOut(**json.loads(row.payload_json)) if row else None
    lang = body.language or (d.language if d else "en")
    text = " ".join(x for x in (d.raw_text if d else "", body.text.strip()) if x) or t(fallback, lang)
    by = same_problem.ref(who) if who else "citizen"
    again = who and session.exec(select(Grievance).where(Grievance.main_case_id == main_id, Grievance.link_kind == kind, Grievance.citizen_hmac == who, Grievance.status != GrievanceStatus.CLOSED)).first()
    if again:
        same_problem.add_update(session, domain, again.id, by, None, "details", redact(text).text, lang, now, emergency=kind == "help")
        return session.get(Grievance, again.id), False
    cat, helps, draft_id = domain.rule(main.category_id, (d and d.location.taluka) or main.taluka), kind == "help", row.id if row else None
    fields = dict(domain=domain.name, category_id=cat.category_id, department_id=cat.responsible_department_id, description=text, description_redacted=redact(text).text,
                  english_text=(d.english_text or None) if d else None, summary_en=(d.summary_en or None) if d else None, language=lang,
                  taluka=(d and d.location.taluka) or main.taluka, locality=d.location.locality if d and d.location.taluka else main.locality,
                  urgency="high", priority="CRITICAL" if helps else cat.default_priority.value, status=GrievanceStatus.SUBMITTED, emergency=helps, citizen_hmac=who,
                  submitted_at=now, due_at=now + timedelta(days=cat.sla_days), policy_version=domain.policy_version, main_case_id=main_id, link_kind=kind,
                  area_cell=row.area_cell if row else None)
    for attempt in range(8):
        g = Grievance(id=next_grievance_id(session), **fields)
        fingerprint(g, domain)
        note = f"needs help themself; belongs to {main_id}" if helps else f"still a problem at this citizen's place; belongs to {main_id}"
        session.add_all([g, StatusEvent(grievance_id=g.id, from_status=None, to_status=g.status, actor="CITIZEN", note=note, at=now)])
        if draft_id:
            mine = session.get(Draft, draft_id)
            mine.confirmed, mine.grievance_id = True, g.id
            session.add(mine)
        processing.queue(session, g, now)
        first_response.expected(session, domain, g)
        try:
            session.commit()
            break
        except IntegrityError:
            session.rollback()
            if attempt == 7:
                raise HTTPException(503, "could not allocate a grievance id, please retry")
    if helps:
        session.add(Alert(kind="emergency", grievance_id=g.id, tier="Critical", message=f"A citizen needs help themself ({main_id}) - shown 108/112", created_at=now))
    if body.session_id:
        citizen_photos.attach(session, body.session_id, g)
    log_human(session, by, "citizen", g.id, "OWN_CASE_FILED", note)
    announce(session, domain, g, "registered", now=now)
    session.commit()
    return g, True


def _filed(request: Request, session: Session, g: Grievance, new: bool, response: Response, main: str, lang: str, urgent: bool) -> dict:
    trigger_notify(request, g.id)
    if new:
        request.app.state.processor.start(g.id)
    else:
        response.status_code = 200
    session.refresh(g)
    return {"grievance_id": g.id, "main_case_id": main, "status": g.status, "new": new, "banner": t("emergency_banner", lang) if urgent else None,
            "text": t("same_help_filed", lang, grievance_id=g.id) if g.link_kind == "help" else None}


@router.post("/grievances/{gid}/help", status_code=201)
def help_me(gid: str, body: JoinIn, request: Request, response: Response, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Trapped, injured, or without food or shelter: an urgent case of their own, linked to the main case and never hidden behind it."""
    g = _load(session, gid)
    if not same_problem.takes_part(g):
        raise HTTPException(404, "there is no case here that can be joined")
    used = session.get(Draft, body.draft_id) if body.draft_id else None
    mine = session.get(Grievance, used.grievance_id) if used and used.confirmed and used.grievance_id and used.session_id == body.session_id else None
    if mine and mine.link_kind == "help":  # tapped twice: the same case and the same numbers to call
        return _filed(request, session, mine, False, response, mine.main_case_id, mine.language, True)
    main, who = same_problem.main_of(session, g), _known(body, request)  # who needs help is not sent away for want of a number
    if body.text and emergency.is_emergency(body.text):
        _call_for_help(request, session, domain, main, body.text)
    main_id = main.id
    own, new = _own_case(request, session, domain, main, who, "help", body, "needs_help_words")
    own_id, lang = own.id, own.language
    if who and session.get(Grievance, main_id).status != GrievanceStatus.CLOSED:
        same_problem.join(session, domain, main_id, who, lang, None, _now(request), needs_help=True, own_case_id=own_id)
    return _filed(request, session, session.get(Grievance, own_id), new, response, main_id, lang, True)


@router.post("/grievances/{gid}/still", status_code=201)
def still(gid: str, body: JoinIn, request: Request, response: Response, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The work was reported as done, but not at this follower's place. It neither approves nor stops the main case: the
    department and the first citizen are told, and the follower gets a case of their own."""
    main, who = _load(session, gid), _identity(body, request)
    f = same_problem.follower_of(session, gid, who) if same_problem.takes_part(main) else None
    if f is None:
        raise HTTPException(403, "only citizens who follow this case can say this")
    now, f_id = _now(request), f.id
    over = main.status == GrievanceStatus.CLOSED and main.closed_at and now - same_problem.aware(main.closed_at) <= timedelta(hours=domain.dispute_window_hours)
    if not (over or main.status == GrievanceStatus.PROVISIONALLY_CLOSED or open_closure_items(session, main)):
        raise HTTPException(409, "the work was not reported as done yet; add details to the case instead")
    if body.text:
        _call_for_help(request, session, domain, main, body.text)
    body.language = body.language or f.language
    own, new = _own_case(request, session, domain, main, who, "still", body, "still_words")
    own_id, lang = own.id, own.language
    if new:
        def tell(record) -> None:
            g, me = session.get(Grievance, gid), session.get(same_problem.CaseFollower, f_id)
            me.own_case_id = own_id
            text = f"A citizen who follows {gid} says that it is still a problem at their place. They have a case of their own: {own_id}."
            session.add_all([me, StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="CITIZEN", note=f"a citizen who follows this case still has the problem at their place ({own_id})", at=now),
                             Alert(kind="still_a_problem", grievance_id=gid, tier="High", message=text, created_at=now)])
            same_problem._to_office(session, g, "still_a_problem", text)
            same_problem._to_citizen(session, g, "first_still", None, g.language)

        chain.in_one(session, tell)
        trigger_notify(request, gid)
    return _filed(request, session, session.get(Grievance, own_id), new, response, gid, lang, bool(own.emergency))


# ---------------------------------------------------------------- area incidents

@router.get("/area-incidents")
def area_incidents(me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    out = []
    for a, g in same_problem.areas(session, domain):
        spot = same_problem.centre(domain, g)
        out.append({**same_problem.card(session, domain, g, "en"), "id": a.id, "title": a.title, "radius_m": a.radius_m, "started_at": a.started_at,
                    "centre": {"lat": round(spot[0], 3), "lon": round(spot[1], 3)} if spot else None})
    return out


@router.get("/grievances/{gid}/area")
def area_of(gid: str, _: str = Depends(require_supervisor), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Where the circle of an area incident would start from."""
    g = _load(session, gid)
    spot = same_problem.centre(domain, same_problem.main_of(session, g)) if same_problem.takes_part(g) else None
    return {"centre": {"lat": round(spot[0], 3), "lon": round(spot[1], 3)} if spot else None, "radius_m": domain.same_problem.join_radius_m, "max_radius_m": domain.same_problem.max_area_m}


@router.post("/area-incidents", status_code=201)
def start(body: AreaIn, request: Request, user: str = Depends(require_supervisor), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    _load(session, body.grievance_id)
    a = same_problem.start_area(session, domain, body.grievance_id, redact(body.title.strip()).text, body.radius_m, user, _now(request))
    return {"id": a.id, "grievance_id": a.grievance_id, "title": a.title, "radius_m": a.radius_m, "started_at": a.started_at}


@router.post("/area-incidents/{area_id}/end")
def end(area_id: int, request: Request, user: str = Depends(require_supervisor), session: Session = Depends(get_session)) -> dict:
    a = same_problem.end_area(session, area_id, user, _now(request))
    return {"id": a.id, "grievance_id": a.grievance_id, "ended_at": a.ended_at}


@router.post("/area-incidents/near")
def near(body: NearIn, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """What the home page shows to people nearby. The position is used for this answer only; it is not stored or logged."""
    return same_problem.near_me(session, domain, same_problem.cell(domain, body.lat, body.lon), body.taluka, body.language)
