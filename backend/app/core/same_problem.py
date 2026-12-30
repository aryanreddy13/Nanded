"""One case for one problem, however often and by however many citizens it is reported.

The first complaint about a problem is the main case and who filed it is the first citizen. Others follow it: joining is
the citizen's own tap, linking two complaints is the supervisor's decision, and the AI does neither (RULE-4). Nothing is
merged or deleted. Confidential cases never take part: not found, not joined, not counted."""
import json
import re
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import h3
from sqlalchemy import update
from sqlmodel import Session, func, select

from app.agents.i18n import status_name, t
from app.agents.logging import log_ai
from app.core import priority
from app.core.dates import aware, day
from app.core.models.closure import haversine_km
from app.core.models.duplicates import locality_coords
from app.db.models import Alert, AreaIncident, CaseFollower, CitizenUpdate, Grievance, GrievanceStatus, ReviewItem, StatusEvent
from app.domain.models import DomainConfig
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.rules.questions import department_names

CLOSED = GrievanceStatus.CLOSED
REPORTED = GrievanceStatus.PROVISIONALLY_CLOSED
REASONS = ("danger", "worse", "near_site", "other")
MINE = ("details", "urgent", "different")
AREA = ("same", "help", "different")


class SameError(Exception):
    def __init__(self, status: int, message: str, rule: str | None = None):
        super().__init__(message)
        self.status, self.message, self.rule = status, message, rule


def takes_part(g: Grievance | None) -> bool:
    """Confidential cases, and those nobody has categorised yet (they could be), stay apart from all of this."""
    return g is not None and g.category_id is not None and not g.sensitive and not g.identity_hiding


def ref(identity: str) -> str:
    return f"citizen:{identity[:8]}"


def cell(domain: DomainConfig, lat: float | None, lon: float | None) -> str | None:
    """The only thing kept of a phone's position (RULE-6)."""
    return h3.latlng_to_cell(lat, lon, domain.same_problem.cell_resolution) if lat is not None and lon is not None else None


def metres(a: str, b: str) -> float:
    return 1000 * haversine_km(*h3.cell_to_latlng(a), *h3.cell_to_latlng(b))


# ---------------------------------------------------------------- how many citizens

def people(session: Session, cases: Iterable[Grievance]) -> dict[str, int | None]:
    """Different citizens per case: who reported it first and everybody who follows. None: confidential, nothing is shown.
    A complaint that the supervisor linked shows the number of its main case."""
    cases = list(cases)
    root = {g.id: g.main_case_id if g.link_kind == "same" and g.main_case_id else g.id for g in cases}
    wanted, joined = sorted(set(root.values())), {}
    for i in range(0, len(wanted), 500):
        joined |= dict(session.exec(select(CaseFollower.grievance_id, func.count()).where(CaseFollower.grievance_id.in_(wanted[i:i + 500])).group_by(CaseFollower.grievance_id)).all())
    return {g.id: 1 + joined.get(root[g.id], 0) if takes_part(g) else None for g in cases}


def with_people(session: Session, rows: list[dict]) -> list[dict]:
    """The same number on every list that shows cases."""
    ids = sorted({r["grievance_id"] for r in rows if r.get("grievance_id")})
    cases = [g for i in range(0, len(ids), 500) for g in session.exec(select(Grievance).where(Grievance.id.in_(ids[i:i + 500])))]
    n = people(session, cases)
    return [r | {"people": n.get(r["grievance_id"])} for r in rows]


def followers(session: Session, gid: str) -> list[CaseFollower]:
    return list(session.exec(select(CaseFollower).where(CaseFollower.grievance_id == gid).order_by(CaseFollower.id)))


def follower_of(session: Session, gid: str, identity: str | None) -> CaseFollower | None:
    return session.exec(select(CaseFollower).where(CaseFollower.grievance_id == gid, CaseFollower.citizen_hmac == identity)).first() if identity else None


def main_of(session: Session, g: Grievance) -> Grievance:
    return (session.get(Grievance, g.main_case_id) or g) if g.main_case_id else g


# ---------------------------------------------------------------- the same place

def _said(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.strip().casefold() == b.strip().casefold()


def _named(g: Grievance, taluka: str | None, locality: str | None) -> bool | None:
    """Whether the named places are the same; None: too little was said to know."""
    if not _said(g.taluka, taluka):
        return False
    return None if not g.locality or not locality else _said(g.locality, locality)


def _area(session: Session, ids: list[str]) -> dict[str, AreaIncident]:
    return {a.grievance_id: a for a in session.exec(select(AreaIncident).where(AreaIncident.grievance_id.in_(ids), AreaIncident.ended_at.is_(None)))} if ids else {}


def centre(domain: DomainConfig, g: Grievance) -> tuple[float, float] | None:
    """About where a case is: the middle of its map cell or of its locality."""
    return h3.cell_to_latlng(g.area_cell) if g.area_cell else locality_coords(domain, g.taluka, g.locality)


def _in_area(domain: DomainConfig, a: AreaIncident, g: Grievance, here: str | None, taluka: str | None, locality: str | None) -> bool | None:
    spot, me = centre(domain, g), h3.cell_to_latlng(here) if here else locality_coords(domain, taluka, locality)
    if spot and me:
        return 1000 * haversine_km(*spot, *me) <= a.radius_m
    return None if _said(g.taluka, taluka) else False


# ---------------------------------------------------------------- finding it

def _open(session: Session, domain: DomainConfig, category_ids: list[str]):
    return select(Grievance).where(Grievance.domain == domain.name, Grievance.status != CLOSED, Grievance.category_id.in_(category_ids),
                                   Grievance.sensitive.is_(False), Grievance.identity_hiding.is_(False)).order_by(Grievance.submitted_at, Grievance.id)


def mine(session: Session, domain: DomainConfig, identity: str | None, category_id: str | None, here: str | None,
         taluka: str | None, locality: str | None) -> tuple[Grievance, bool] | None:
    """An open case that this citizen filed or follows for this problem, and whether that is certain. Compared with the
    citizen's open cases, whenever they were filed, and with other problems of the same subject, which only makes a question."""
    cat = domain.categories.get(category_id or "")
    if not identity or cat is None:
        return None
    subject = [c.category_id for c in domain.categories.values() if c.category == cat.category]
    follows = select(CaseFollower.grievance_id).where(CaseFollower.citizen_hmac == identity)
    maybe = None
    for g in session.exec(_open(session, domain, subject).where((Grievance.citizen_hmac == identity) | Grievance.id.in_(follows))):
        named = _named(g, taluka, locality)
        if g.area_cell and here:  # the phone may be at home by now, so a place far away only leaves the names
            place = True if metres(g.area_cell, here) <= domain.same_problem.join_radius_m else (None if named else named)
        else:
            place = True if named is None and not g.locality and not locality else named
        if place is False:
            continue
        if place and g.category_id == category_id:
            return g, True
        maybe = maybe or (g, False)
    return maybe


def nearby(session: Session, domain: DomainConfig, identity: str | None, category_id: str | None, here: str | None,
           taluka: str | None, locality: str | None) -> tuple[Grievance, bool] | None:
    """The main case of other citizens for the same kind of problem in the same area, and whether the area is certain."""
    if category_id not in domain.categories:
        return None
    rows = list(session.exec(_open(session, domain, [category_id]).where(Grievance.main_case_id.is_(None), Grievance.status != REPORTED)))
    areas, found = _area(session, [g.id for g in rows]), []
    for g in rows:
        if identity and (g.citizen_hmac == identity or follower_of(session, g.id, identity)):
            continue
        far = metres(g.area_cell, here) if g.area_cell and here else None
        close = far <= domain.same_problem.join_radius_m if far is not None else _named(g, taluka, locality)
        if not close and (a := areas.get(g.id)) is not None and (wide := _in_area(domain, a, g, here, taluka, locality)) is not False:
            close = wide
        if close is not False:
            found.append((not close, far or 0.0, aware(g.submitted_at), g.id, g))
    return (min(found)[4], not min(found)[0]) if found else None


# ---------------------------------------------------------------- what is shown

def _names(domain: DomainConfig, g: Grievance, lang: str) -> tuple[str, str, str]:
    from app.agents.nodes.intake import _cat_label

    office = department_names(domain, g.department_id) or {}
    return _cat_label(domain.categories[g.category_id], domain, lang), g.locality or g.taluka, office.get(lang) or office.get("en") or t("the_department", lang)


def count_words(n: int, lang: str) -> str:
    return t("people_one" if n == 1 else "people_many", lang, n=n)


def card(session: Session, domain: DomainConfig, g: Grievance, lang: str) -> dict:
    """What anybody may know about an ordinary case. Never another citizen's words or photos, never who they are."""
    n = people(session, [g])[g.id]
    problem, place, office = _names(domain, g, lang)
    area = _area(session, [g.id]).get(g.id)
    return {"grievance_id": g.id, "people": n, "people_text": count_words(n, lang) if n else None, "problem": problem, "place": place, "department": office,
            "status": g.status, "status_text": status_name(g.status, lang), "due_at": g.rework_due_at or g.due_at, "area_title": area.title if area else None}


def match(session: Session, domain: DomainConfig, kind: str, g: Grievance, sure: bool, lang: str) -> dict:
    c = card(session, domain, g, lang)
    key = ("same_mine" if sure else "same_mine_ask") if kind == "mine" else "same_area" if sure else "same_area_ask"
    return {"kind": kind, "sure": sure, **c, "choices": list(MINE if kind == "mine" else AREA), "say": t("same_say", lang), "ask_number": t("same_number", lang),
            "text": t(key, lang, grievance_id=g.id, problem=c["problem"], place=c["place"], department=c["department"], status=c["status_text"], people=c["people_text"], due=day(c["due_at"]))}


SAID = {  # what a caller may answer; the longest that fits wins
    "different": ("different", "another problem", "new problem", "not the same", "not same", "new complaint", "अलग", "दूसरी समस्या", "नई शिकायत", "नई समस्या", "वही नहीं", "वेगळी", "वेगळा", "वेगळे", "दुसरी समस्या", "नवीन तक्रार", "तीच नाही"),
    "help": ("i need help", "need help", "help me", "help", "मदद चाहिए", "मदद", "मदत हवी", "मदत"),
    "same": ("same", "join", "this one", "that one", "वही", "यही", "जोड़", "जुड़", "समान", "तीच", "हीच", "तोच", "हाच", "सामील"),
}
YES = {"1", "yes", "yes it is", "yes please", "haan", "ho", "हाँ", "हां", "जी हाँ", "होय", "हो"}
NO = {"no", "no it is not", "nahi", "नहीं", "नाही"}


def spoken_choice(words: str) -> str | None:
    """same, help or different, from what a caller answered. None: it was none of them, and the caller is asked again."""
    said = " ".join(re.sub(r"[.,!?।'\"]", " ", words.lower()).split())
    if said in YES:
        return "same"
    if said in NO:
        return "different"
    if re.search(r"\bno help\b|(don.?t|do not) need help|मदद नहीं|मदत नको", said):
        said = re.sub(r"help|मदद|मदत", "", said)
    return next((c for c, ways in SAID.items() if any(re.search(rf"(?<!\w){re.escape(w)}", said) for w in ways)), None)


def look(session: Session, domain: DomainConfig, identity: str | None, category_id: str | None, here: str | None, taluka: str | None,
         locality: str | None, lang: str) -> dict | None:
    """The citizen's own case first, then one of other citizens. Reads only."""
    if hit := mine(session, domain, identity, category_id, here, taluka, locality):
        return match(session, domain, "mine", *hit, lang)
    if hit := nearby(session, domain, identity, category_id, here, taluka, locality):
        return match(session, domain, "area", *hit, lang)
    return None


def view(session: Session, domain: DomainConfig, g: Grievance, staff: bool, words: bool, me: str | None = None) -> dict:
    """The part of a case's page about this. `staff`: a department or the supervisor; `words`: they may also read the case; `me`: the logged-in citizen."""
    role = None if not me or not takes_part(g) else "first" if g.citizen_hmac == me else "follower" if follower_of(session, g.id, me) else None
    out = {"my_role": role, "people": people(session, [g])[g.id], "main_case": None, "area_incident": None, "link_kind": g.link_kind if takes_part(g) else None}
    if takes_part(g):
        if g.main_case_id and takes_part(m := session.get(Grievance, g.main_case_id)):
            office = department_names(domain, m.department_id)
            out["main_case"] = {"grievance_id": m.id, "status": m.status, "department_name": office, "due_at": m.rework_due_at or m.due_at, "closed_with": g.closed_with is not None}
        if a := _area(session, [g.id]).get(g.id):
            out["area_incident"] = {"id": a.id, "title": a.title, "radius_m": a.radius_m, "started_at": a.started_at}
    if not staff:
        return out
    now = datetime.now(timezone.utc)
    rows = session.exec(select(CitizenUpdate).where(CitizenUpdate.grievance_id == g.id, CitizenUpdate.moved_to.is_(None)).order_by(CitizenUpdate.id.desc())).all() if words else []
    linked = session.exec(select(Grievance).where(Grievance.main_case_id == g.id).order_by(Grievance.id)).all() if takes_part(g) else []
    return {**out,
            "citizen_updates": [{"id": u.id, "kind": u.kind, "reason": u.reason, "text": u.text, "language": u.language, "at": u.at, "from_follower": u.follower_id is not None, "urgent": u.urgent,
                                 "emergency": u.emergency, "reply_by": u.reply_by, "late": bool(u.urgent and not u.answered_at and u.reply_by and aware(u.reply_by) < now),
                                 "answer": u.answer, "answered_at": u.answered_at, "answered_by": u.answered_by, "photos": json.loads(u.photos_json or "[]")} for u in rows],
            "followers": [{"joined_at": f.joined_at, "language": f.language, "words": f.words, "needs_help": f.needs_help, "own_case_id": f.own_case_id}
                          for f in followers(session, g.id)] if words and takes_part(g) else [],
            "linked_cases": [{"grievance_id": x.id, "kind": x.link_kind, "status": x.status, "emergency": x.emergency, "locality": x.locality or x.taluka} for x in linked]}


def urgent_ids(session: Session, ids: set[str]) -> set[str]:
    return set(session.exec(select(CitizenUpdate.grievance_id).where(CitizenUpdate.urgent.is_(True), CitizenUpdate.answered_at.is_(None), CitizenUpdate.moved_to.is_(None)))) & ids


# ---------------------------------------------------------------- what a citizen adds

def _to_office(session: Session, g: Grievance, template: str, text: str) -> None:
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{g.officer_id}" if g.officer_id else "officer:SUPERVISOR", template=template, body=text,
                                                grievance_id=g.id, tier=(g.priority or "LOW").title()))


def _system(session: Session, record, now: datetime, gid: str, tool: str, decision: str, summary: str) -> None:
    log_ai(SimpleNamespace(session=session, now=lambda: now, record=record), tool=tool, record_id=gid, decision=decision, confidence=1.0, summary=summary, policy_rule=None)


def _to_supervisor(session: Session, domain: DomainConfig, g: Grievance, kind: str, tier: str, text: str, now: datetime) -> None:
    session.add(Alert(kind=kind, grievance_id=g.id, tier=tier, message=text, created_at=now))
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{domain.accounts.supervisor_id}", template=kind, body=text, grievance_id=g.id, tier=tier))


def add_update(session: Session, domain: DomainConfig, gid: str, who: str, follower_id: int | None, kind: str, text: str, lang: str, now: datetime, *,
               reason: str | None = None, emergency: bool = False, draft_id: str | None = None, photos: list[str] | None = None, also=None) -> dict:
    """Keep the citizen's words with the case and tell its department. An urgent one, or an emergency, has to be answered in
    time. The priority follows new facts, never the number of messages. One transaction, also for several servers."""
    cfg = domain.same_problem

    def work(record) -> dict:
        g = session.get(Grievance, gid, populate_existing=True)
        if g.status == CLOSED:
            raise SameError(409, "this case is closed; file a new complaint if the problem is back")
        why, urgent = None, kind == "urgent" or emergency
        if urgent and not emergency:
            earlier = session.exec(select(CitizenUpdate).where(CitizenUpdate.grievance_id == gid, CitizenUpdate.by == who, CitizenUpdate.urgent.is_(True),
                                                               CitizenUpdate.moved_to.is_(None))).all()
            recent = any(now - aware(u.at) < timedelta(hours=cfg.urgent_every_hours) for u in earlier)
            if recent and (reason == "other" or reason in {u.reason for u in earlier}):
                urgent, why = False, "once_a_day"
        row = CitizenUpdate(grievance_id=gid, by=who, follower_id=follower_id, kind=kind, reason=reason, text=text, language=lang, at=now, urgent=urgent, emergency=emergency,
                            reply_by=now + timedelta(hours=cfg.urgent_reply_hours) if urgent else None, draft_id=draft_id, photos_json=json.dumps(photos) if photos else None)
        session.add(row)
        if also:
            also(record)
        if emergency:
            g.emergency = True
            session.add_all([g, Alert(kind="emergency", grievance_id=gid, tier="Critical", message="Emergency phrase in what the citizen added - citizen shown 108/112", created_at=now)])
        if urgent:
            before, was = g.priority, g.adaptive_score
            priority.recalculate(session, domain, g, now, "citizen_facts", f"new facts from the citizen ({'emergency' if emergency else reason}); a recommendation", record)
            said = f"Citizen says urgent: {gid} ({'emergency' if emergency else (reason or 'other').replace('_', ' ')}). Answer by {aware(row.reply_by):%Y-%m-%d %H:%M} UTC. " \
                   f"Priority {before} to {g.priority} (score {was if was is not None else '-'} to {g.adaptive_score}), a recommendation."
            session.add(Alert(kind="citizen_urgent", grievance_id=gid, tier="Critical" if emergency else "High", message=said, created_at=now))
        else:
            said = f"The citizen added something to {gid}. Open the case to read it."
        _to_office(session, g, "citizen_urgent" if urgent else "citizen_update", said)
        record(HumanRecord(actor="HUMAN", user_id=who, timestamp=now, tool="citizen", record_id=gid, decision="CITIZEN_URGENT" if urgent else "CITIZEN_UPDATE",
                           note=f"{kind}{f', {reason}' if reason else ''}; no new case was made"))
        session.flush()
        return {"id": row.id, "grievance_id": gid, "urgent": urgent, "why": why, "emergency": emergency, "reply_by": row.reply_by, "status": g.status}

    return chain.in_one(session, work)


def answer_update(session: Session, domain: DomainConfig, gid: str, uid: int, by: str, text: str, now: datetime) -> dict:
    def work(record) -> dict:
        u, g = session.get(CitizenUpdate, uid, populate_existing=True), session.get(Grievance, gid)
        if u is None or u.grievance_id != gid or u.moved_to:
            raise SameError(404, "there is no such message in this case")
        if u.answered_at:
            raise SameError(409, "this message was already answered")
        u.answer, u.answered_at, u.answered_by = text, now, by
        session.add(u)
        f = session.get(CaseFollower, u.follower_id) if u.follower_id else None
        _to_citizen(session, g, "update_answered", f, u.language, answer=text)
        record(HumanRecord(actor="HUMAN", user_id=by, timestamp=now, tool="citizen_update", record_id=gid, decision="CITIZEN_ANSWERED", note=None if not takes_part(g) else text))
        return {"id": uid, "answered_at": now}

    return chain.in_one(session, work)


def tick(session: Session, domain: DomainConfig, now: datetime) -> int:
    """Whoever says that it is urgent must be answered in time; otherwise the supervisor hears of it, once."""
    late = session.exec(select(CitizenUpdate.id, CitizenUpdate.grievance_id).join(Grievance, Grievance.id == CitizenUpdate.grievance_id).where(
        CitizenUpdate.urgent.is_(True), CitizenUpdate.answered_at.is_(None), CitizenUpdate.told_at.is_(None), CitizenUpdate.moved_to.is_(None), CitizenUpdate.reply_by < now,
        Grievance.status != CLOSED, Grievance.domain == domain.name)).all()
    session.commit()
    n = 0
    for uid, gid in late:
        def work(record, uid=uid, gid=gid) -> bool:
            got = session.execute(update(CitizenUpdate).where(CitizenUpdate.id == uid, CitizenUpdate.told_at.is_(None), CitizenUpdate.answered_at.is_(None))
                                  .values(told_at=now).execution_options(synchronize_session=False)).rowcount
            if got:
                g = session.get(Grievance, gid)
                text = f"{g.department_id} has not answered the citizen who says that {gid} is urgent ({domain.same_problem.urgent_reply_hours} hours)."
                _to_supervisor(session, domain, g, "urgent_unanswered", "High", text, now)
                _system(session, record, now, gid, "citizen_update", "URGENT_UNANSWERED", text)
            return bool(got)

        n += bool(chain.in_one(session, work))
    return n


def many_cases(session: Session, domain: DomainConfig, g: Grievance, now: datetime) -> None:
    """Many new cases from one phone are all accepted, and grouped in one alert for the supervisor."""
    cfg = domain.same_problem
    if not g.citizen_hmac:
        return
    ids = list(session.exec(select(Grievance.id).where(Grievance.citizen_hmac == g.citizen_hmac, Grievance.submitted_at > now - timedelta(hours=cfg.many_cases_hours)).order_by(Grievance.id)))
    if len(ids) <= cfg.many_cases:
        return
    text = f"{len(ids)} new cases from one phone within {cfg.many_cases_hours} hours, all accepted. Look at them together: {', '.join(ids)}"
    a = session.exec(select(Alert).where(Alert.kind == "many_cases", Alert.grievance_id.in_(ids), Alert.acknowledged_by.is_(None)).order_by(Alert.id.desc())).first()
    if a is None:
        a = Alert(kind="many_cases", grievance_id=g.id, tier="Medium", message=text, created_at=now)
    a.message = text
    session.add(a)
    session.commit()


# ---------------------------------------------------------------- other citizens

def _to_citizen(session: Session, g: Grievance, template: str, f: CaseFollower | None, lang: str, **values) -> None:
    from app.core.closure_flow import citizen_ref

    to = f"citizen:{f.citizen_hmac[:16]}" if f else citizen_ref(g)
    if to is None or (f and f.citizen_hmac.startswith("case:")):
        return
    Notifier.mock(session).send(OutgoingMessage(channel="whatsapp", recipient_ref=to, template=template, body=t(template, lang, grievance_id=g.id, **values), grievance_id=g.id,
                                                tier=(g.priority or "LOW").title()))


FOLLOWER_TEXT = {"accepted": "follower_accepted", "moved": "follower_moved", "work_order": "follower_in_progress", "in_progress": "follower_in_progress", "escalated": "follower_escalated",
                 "handed_up": "follower_escalated", "human_intervention": "follower_escalated", "resolved": "follower_reported", "closed": "follower_closed",
                 "reopened": "follower_reopened", "reopened_higher": "follower_reopened"}


def tell_followers(session: Session, domain: DomainConfig, g: Grievance, event: str) -> int:
    """One message for one change to everybody who follows, each in their language. Part of the caller's transaction."""
    template = FOLLOWER_TEXT.get(event)
    if template is None or not takes_part(g):
        return 0
    rows = [f for f in followers(session, g.id) if not f.citizen_hmac.startswith("case:")]
    size, office = domain.same_problem.message_batch, department_names(domain, g.department_id) or {}
    for i in range(0, len(rows), size):
        for f in rows[i:i + size]:
            _to_citizen(session, g, template, f, f.language, department=office.get(f.language) or office.get("en") or t("the_department", f.language))
        session.flush()
    return len(rows)


def join(session: Session, domain: DomainConfig, gid: str, identity: str, lang: str, words: str | None, now: datetime, *, needs_help: bool = False,
         own_case_id: str | None = None, also=None) -> tuple[Grievance, CaseFollower | None, bool]:
    """The citizen's own tap. Returns the main case, the follower (None: they reported it first) and whether they are new.
    However many join at once, each counts once and nobody is lost."""
    def work(record):
        g = session.get(Grievance, gid)
        if not takes_part(g):
            raise SameError(404, "there is no case here that can be joined")
        g = main_of(session, g) if g.link_kind == "same" else g
        if g.status == CLOSED or (g.status == REPORTED and not own_case_id):
            raise SameError(409, "the work on this case was already reported; file a new complaint if you still have the problem")
        if g.citizen_hmac == identity:
            if also:
                also(record, g, None)
            return g.id, None, False
        f, new = follower_of(session, g.id, identity), False
        if f is None:
            f, new = CaseFollower(grievance_id=g.id, citizen_hmac=identity, joined_at=now, language=lang), True
        f.words = f.words or words
        f.needs_help = f.needs_help or needs_help
        f.own_case_id = own_case_id or f.own_case_id
        session.add(f)
        session.flush()
        if also:
            also(record, g, f)
        if new:
            _to_citizen(session, g, "follower_joined", f, lang)
            record(HumanRecord(actor="HUMAN", user_id=ref(identity), timestamp=now, tool="citizen", record_id=g.id, decision="JOINED_CASE",
                               note="reports the same problem; follows this case, no new record" if not own_case_id else f"has a case of their own for it: {own_case_id}"))
        return g.id, f.id, new

    main_id, fid, new = chain.in_one(session, work)
    refresh_priority(session, domain, main_id, now)
    g = session.get(Grievance, main_id)
    look_for_disaster(session, domain, g, now)
    session.refresh(g)
    return g, session.get(CaseFollower, fid) if fid else None, new


def refresh_priority(session: Session, domain: DomainConfig, gid: str, now: datetime) -> None:
    """More different citizens count for more, through the signal that is there already (RULE-10)."""
    def work(record) -> None:
        g = session.get(Grievance, gid, populate_existing=True)
        if g.status not in priority.DONE and priority.stale(session, domain, [g], now):
            priority.recalculate(session, domain, g, now, "citizens", "more citizens reported the same problem", record)

    g = session.get(Grievance, gid)
    if g.status not in priority.DONE and g.adaptive_score is not None and priority.stale(session, domain, [g], now):
        chain.in_one(session, work)


def look_for_disaster(session: Session, domain: DomainConfig, g: Grievance, now: datetime) -> bool:
    """Enough different citizens with one problem in one area within a short time: the supervisor should look. Nothing else
    happens by itself."""
    cfg = domain.same_problem
    if not takes_part(g):
        return False
    since, close = now - timedelta(hours=cfg.disaster_hours), []
    for x in session.exec(_open(session, domain, [g.category_id])):
        near = metres(x.area_cell, g.area_cell) <= cfg.join_radius_m if x.area_cell and g.area_cell else _named(x, g.taluka, g.locality)
        if x.id == g.id or near:
            close.append(x)
    who = {x.citizen_hmac for x in close if x.citizen_hmac and aware(x.submitted_at) > since}
    ids = [x.id for x in close]
    who |= {h for h in session.exec(select(CaseFollower.citizen_hmac).where(CaseFollower.grievance_id.in_(ids), CaseFollower.joined_at > since)) if not h.startswith("case:")}
    if len(who) < cfg.disaster_reporters or _area(session, ids):
        return False
    told = select(Alert.id).where(Alert.kind == "area_incident", Alert.grievance_id.in_(ids), Alert.created_at > since)
    if session.exec(told).first():
        return False
    main = min((x for x in close if x.main_case_id is None), key=lambda x: (aware(x.submitted_at), x.id), default=g)

    def work(record) -> bool:
        if session.exec(told).first():
            return False
        text = f"{len(who)} different citizens reported {domain.categories[g.category_id].subcategory} at {main.locality or main.taluka} within {cfg.disaster_hours} hours. " \
               f"Decide whether {main.id} is an area incident (recommendation)."
        _to_supervisor(session, domain, main, "area_incident", "Critical", text, now)
        _system(session, record, now, main.id, "area_incident", "SUPERVISOR_TOLD", text)
        return True

    return chain.in_one(session, work)


# ---------------------------------------------------------------- linked by the supervisor

def link_cases(session: Session, domain: DomainConfig, a: Grievance, b: Grievance, user: str, now: datetime) -> str | None:
    """The supervisor confirmed that two complaints are about one problem. The earliest is the main case; the other keeps its
    number and history and its citizens follow the main case. Part of the caller's transaction."""
    x, y = main_of(session, a), main_of(session, b)
    if x.id == y.id or not (takes_part(x) and takes_part(y)) or CLOSED in (x.status, y.status):
        return None
    main, other = sorted((x, y), key=lambda g: (aware(g.submitted_at), g.id))
    for g in session.exec(select(Grievance).where(Grievance.main_case_id == other.id)).all():
        g.main_case_id = main.id
        session.add(g)
    other.main_case_id, other.link_kind = main.id, "same"
    session.add(other)
    there = {f.citizen_hmac for f in followers(session, main.id)} | {main.citizen_hmac}
    first = CaseFollower(grievance_id=main.id, citizen_hmac=other.citizen_hmac or f"case:{other.id}", language=other.language, own_case_id=other.id, joined_at=now)
    for f in [first, *(CaseFollower(grievance_id=main.id, citizen_hmac=f.citizen_hmac, language=f.language, words=f.words, needs_help=f.needs_help, own_case_id=f.own_case_id, joined_at=f.joined_at)
                       for f in followers(session, other.id))]:
        if f.citizen_hmac not in there:
            there.add(f.citizen_hmac)
            session.add(f)
    for g, text in ((other, f"the same problem as {main.id}, which was reported first: its progress counts for this complaint too. This number and history stay"),
                    (main, f"the complaint {other.id} is about the same problem and follows this case")):
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=user, note=text, at=now))
    _to_citizen(session, other, "follower_linked", None, other.language, main=main.id)
    session.flush()
    return main.id


def close_linked(session: Session, domain: DomainConfig, main: Grievance, by: str, now: datetime, record) -> list[str]:
    """The main case is closed: the complaints that the supervisor linked to it close with it. Whoever needs help themself, or
    still has the problem at their place, keeps an open case. Part of the caller's transaction."""
    from app.core import tasks
    from app.core.closure_flow import status_event

    done = []
    for g in session.exec(select(Grievance).where(Grievance.main_case_id == main.id, Grievance.link_kind == "same", Grievance.status != CLOSED).order_by(Grievance.id)).all():
        if not takes_part(g) or tasks.pending(session, g.id):  # there is still something to do in it
            continue
        status_event(session, g, CLOSED, "CITIZEN" if by.startswith("citizen:") else "HUMAN", by, f"closed with the main case {main.id}")
        g.closed_at, g.closed_with = now, main.id
        session.add(g)
        for item in session.exec(select(ReviewItem).where(ReviewItem.grievance_id == g.id, ReviewItem.state.in_(("open", "info_requested")))):
            item.state, item.decided_by, item.decided_at = "superseded", by, now
            session.add(item)
        record(HumanRecord(actor="HUMAN", user_id=by, timestamp=now, tool="same_problem", record_id=g.id, decision="CLOSED_WITH_MAIN_CASE", note=f"main case {main.id}"))
        done.append(g.id)
    return done


def may_reopen_linked(domain: DomainConfig, g: Grievance, now: datetime) -> bool:
    """A complaint that closed with its main case can be reopened by its own citizen within the usual time."""
    return g.status == CLOSED and g.closed_with is not None and g.closed_at is not None and now - aware(g.closed_at) <= timedelta(hours=domain.dispute_window_hours)


# ---------------------------------------------------------------- a whole area

def areas(session: Session, domain: DomainConfig) -> list[tuple[AreaIncident, Grievance]]:
    rows = session.exec(select(AreaIncident, Grievance).join(Grievance, Grievance.id == AreaIncident.grievance_id).where(
        AreaIncident.ended_at.is_(None), Grievance.domain == domain.name, Grievance.status != CLOSED).order_by(AreaIncident.id)).all()
    return [(a, g) for a, g in rows if takes_part(g)]


def near_me(session: Session, domain: DomainConfig, here: str | None, taluka: str | None, lang: str) -> list[dict]:
    return [card(session, domain, g, lang) | {"area_id": a.id} for a, g in areas(session, domain)
            if g.status != REPORTED and _in_area(domain, a, g, here, taluka, None) is not False]


def start_area(session: Session, domain: DomainConfig, gid: str, title: str, radius_m: int, user: str, now: datetime) -> AreaIncident:
    """Start one, or give the running one another title or size."""
    def work(record) -> int:
        g = session.get(Grievance, gid)
        if not takes_part(g):
            raise SameError(409, "a confidential case cannot be an area incident", "RULE-1")
        g = main_of(session, g)
        if g.status == CLOSED:
            raise SameError(409, "this case is closed")
        a = _area(session, [g.id]).get(g.id)
        changed = a is not None
        a = a or AreaIncident(grievance_id=g.id, title=title, radius_m=radius_m, started_by=user, started_at=now)
        a.title, a.radius_m = title, min(radius_m, domain.same_problem.max_area_m)
        session.add(a)
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=user, at=now,
                                note=f"area incident {'changed' if changed else 'started'}: {title}, {a.radius_m} m around the case"))
        record(HumanRecord(actor="HUMAN", user_id=user, timestamp=now, tool="area_incident", record_id=g.id, decision="AREA_CHANGED" if changed else "AREA_STARTED", note=f"{title}; {a.radius_m} m"))
        session.flush()
        return a.id

    return session.get(AreaIncident, chain.in_one(session, work))


def end_area(session: Session, area_id: int, user: str, now: datetime) -> AreaIncident:
    def work(record) -> int:
        a = session.get(AreaIncident, area_id, populate_existing=True)
        if a is None or a.ended_at:
            raise SameError(404, "there is no such running area incident")
        g = session.get(Grievance, a.grievance_id)
        a.ended_at, a.ended_by = now, user
        session.add_all([a, StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=user, note="area incident ended", at=now)])
        record(HumanRecord(actor="HUMAN", user_id=user, timestamp=now, tool="area_incident", record_id=g.id, decision="AREA_ENDED", note=a.title))
        return a.id

    return session.get(AreaIncident, chain.in_one(session, work))
