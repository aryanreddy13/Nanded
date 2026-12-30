"""The final report of a closed case, by email to the supervisor, the department and CASE_REPORT_EMAIL: everything recorded about it, with its photos.

Confidential cases (RULE-1, RULE-6): the citizen's words are the redacted ones, and exact positions and photos stay in the
console. Phone numbers are never in the report, because they are never stored. One email per closing; a failed one is tried
again by the watchdog, three times in all, for a day; then supervisors get an alert, and a restart of the server tries once more."""
import base64
import hashlib
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.config import Settings
from app.core import rework
from app.core import citizen_photos
from app.core.models.evidence import find_file
from app.db.models import (Alert, CaseReport, CitizenAnswer, ClosureReport, Evidence, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage,
                           ReviewItem, StatusEvent, WorkOrder)
from app.domain.models import DomainConfig
from app.notify import report_page
from app.notify.channels import is_placeholder
from app.notify.gmail import way, why

log = logging.getLogger("nyaya.case_report")
URL = "https://api.resend.com/emails"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_TRIES, KEEP_TRYING = 3, timedelta(hours=24)
MAX_PHOTOS, MAX_PHOTO_BYTES = 10, 15 * 1024 * 1024
TOOL = "case_report"
_lock = threading.Lock()

Section = tuple[str, list[str]]


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _at(t: datetime | None) -> str:
    return f"{_aware(t).astimezone(IST):%d %b %Y, %H:%M} IST" if t else "not recorded"


def _who(domain: DomainConfig, officer_id: str | None) -> str:
    o = domain.officers.get(officer_id or "")
    return f"{o.name}, {officer_id}" if o else officer_id or "nobody"


def _spot(lat: float | None, lon: float | None, hidden: bool) -> str:
    if lat is None or lon is None:
        return "no location given"
    return "location given (confidential, see the console)" if hidden else f"at {lat:.6f}, {lon:.6f}"


def build(session: Session, domain: DomainConfig, g: Grievance) -> tuple[str, list[Section]]:
    """The subject and every recorded detail, in the order things happened within each part."""
    def rows(model):
        return list(session.exec(select(model).where(model.grievance_id == g.id).order_by(model.id)))

    hidden = g.sensitive or g.identity_hiding or g.category_id is None
    unnamed = hidden or bool(g.anonymous)  # the citizen's own words and exact position stay in the console
    cat, dep = domain.categories.get(g.category_id or ""), domain.departments.get(g.department_id or "")
    closed, took = _aware(g.closed_at), _aware(g.closed_at) - _aware(g.submitted_at)
    late = closed - _aware(g.due_at)
    again = rework.view(g, rework.rounds(session, g.id), rows(StatusEvent), closed)["rework"]
    files = rows(Evidence)
    reports = rows(ClosureReport)
    newest = reports[-1].id if reports else None
    records = [json.loads(e.record_json) for e in session.exec(select(LedgerEntry).where(LedgerEntry.record_json.contains(g.id)).order_by(LedgerEntry.seq))]
    records = [r for r in records if r.get("record_id") == g.id and r.get("tool") != TOOL]
    photos = citizen_photos.of_case(session, g.id)
    parts: list[Section] = [
        ("Case", [
            f"Number: {g.id}", f"Status: {g.status.value}", f"Confidential: {'yes' if hidden else 'no'}", f"Anonymous: {'yes, the details are only in the console' if g.anonymous else 'no'}",
            f"Category: {f'{cat.category} / {cat.subcategory} ({cat.category_id})' if cat else 'not set'}",
            f"Department: {f'{dep.department_name} ({dep.department_id})' if dep else 'not set'}",
            f"Department: {_who(domain, g.officer_id)}", f"Language: {g.language}", f"Emergency words found: {'yes' if g.emergency else 'no'}",
            f"Incident: {g.incident_id or 'none'}"]),
        ("Place", [f"Taluka: {g.taluka}", f"Area: {g.locality or 'not given'}", f"Checked: {g.location_status}",
                   f"Position: {_spot(g.lat, g.lon, unnamed)}"]),
        ("What the citizen said", [g.description_redacted if unnamed else g.description]
         + ([f"In short: {g.summary_en}"] if g.summary_en else []) + [f"Photos from the citizen: {len(photos)}"]),
        ("Time", [
            f"Submitted: {_at(g.submitted_at)}", f"Due: {_at(g.due_at)}", f"Closed: {_at(g.closed_at)}",
            f"Took: {took.days} days {took.seconds // 3600} hours",
            f"{'Original deadline' if again else 'Deadline'}: {'met' if late <= timedelta(0) else f'missed by {late.days} days {late.seconds // 3600} hours'}",
            *(f"Rework {r['round']}: from {_at(r['from'])}, due {_at(r['due_at'])}, {r['status']}" for r in again)]),
        ("Priority and scores (recommendations)", [
            f"Priority: {g.priority}" + (f", score {g.priority_score:.2f}" if g.priority_score is not None else ""),
            f"Chance of missing the deadline: {f'{g.p_miss:.0%}' if g.p_miss is not None else 'not estimated'}",
            f"Closure risk: {f'{g.closure_risk:.2f}' if g.closure_risk is not None else 'not scored'}"]),
        ("History", [f"{_at(e.at)}: {e.from_status or 'new'} to {e.to_status}, by {e.user_id or e.actor}{f'. {e.note}' if e.note else ''}" for e in rows(StatusEvent)]),
        ("Work orders", [f"{_at(w.created_at)}: to {_who(domain, w.officer_id)}, by {w.created_by}. {w.instructions}" for w in rows(WorkOrder)]),
        ("Closure reports", [line for r in reports for line in [
            f"{_at(r.created_at)}: {_who(domain, r.officer_id)}. {r.action_text}",
            *(f"   Photo taken {_at(f.taken_at)}, {_spot(f.lat, f.lon, unnamed)}, SHA-256 {f.sha256}" for f in files if (f.report_id or newest) == r.id)]]),
        ("The citizen's answer", [f"{_at(a.at)}: {'approved the work' if a.answer == 'ACCEPTED' else 'refused the work'}{f'. {a.reason}' if a.reason and not hidden else ''}"
                                   for a in session.exec(select(CitizenAnswer).where(CitizenAnswer.grievance_id == g.id).order_by(CitizenAnswer.at))]),
        ("Reviews by people", [f"{_at(i.created_at)}: {i.kind}, {i.state}{f' by {i.decided_by} at {_at(i.decided_at)}' if i.decided_by else ''}. {i.reason}" for i in rows(ReviewItem)]),
        ("Alerts", [f"{_at(a.created_at)}: {a.kind}, {a.tier}. {a.message}" for a in rows(Alert)]),
        ("Messages recorded", [f"{_at(m.created_at)}: {m.channel} to {m.recipient_ref.split(':')[0]}, {m.template}. {m.body_redacted}" for m in rows(OutboxMessage)]),
        ("Audit ledger", [f"{str(r.get('timestamp', ''))[:19]}: {r.get('actor')} {r.get('user_id') or r.get('model') or ''}, {r.get('tool')}: {r.get('decision')}"
                          + (f", confidence {r['confidence']:.2f}" if isinstance(r.get("confidence"), (int, float)) else "")
                          + (f", {r['policy_rule']}" if r.get("policy_rule") else "")
                          + (f". {r.get('reasoning_summary') or r.get('note')}" if r.get("reasoning_summary") or r.get("note") else "") for r in records]),
    ]
    return f"Case {g.id} closed: {'confidential case' if hidden else f'{cat.subcategory}, {g.taluka}'}", [(t, lines or ["none"]) for t, lines in parts]


def _photos(session: Session, settings: Settings, g: Grievance) -> list[dict[str, str]]:
    """Before (citizen) and after (department) photos, up to the size an email can carry; none for confidential cases."""
    if g.sensitive or g.identity_hiding or g.category_id is None:
        return []
    root = settings.evidence_dir or settings.repo_root / "data" / "evidence"
    found: list[tuple[str, Path | None]] = [(f"before-{n}", citizen_photos.file_of(session, settings, g.id, p.id))
                                            for n, p in enumerate(citizen_photos.of_case(session, g.id), 1)]
    after = dict.fromkeys(e.sha256 for e in session.exec(select(Evidence).where(Evidence.grievance_id == g.id).order_by(Evidence.id)))
    found += [(f"after-{n}", find_file(root, g.id, sha)) for n, sha in enumerate(after, 1)]
    out, size = [], 0
    for name, path in found:
        if path is None or len(out) == MAX_PHOTOS or size + path.stat().st_size > MAX_PHOTO_BYTES:
            continue
        size += path.stat().st_size
        out.append({"filename": name + path.suffix, "content_id": name, "content": base64.b64encode(path.read_bytes()).decode("ascii")})
    return out


def full_record(gid: str, subject: str, parts: list[Section]) -> dict[str, str]:
    text = subject + "\n\n" + "\n\n".join(f"{title.upper()}\n" + "\n".join(lines) for title, lines in parts)
    return {"filename": f"{gid}-full-record.txt", "content": base64.b64encode(("\ufeff" + text).encode("utf-8")).decode("ascii")}  # the mark tells Notepad it is UTF-8


class Reporter:
    def __init__(self, key: str, sender: str, to: str | list[str], transport: httpx.BaseTransport | None = None):
        self.sender, self.to = sender, [to] if isinstance(to, str) else to
        self.client = httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=40.0, transport=transport)

    def send(self, key: str, subject: str, text: str, page: str, attachments: list[dict[str, str]]) -> bool:
        body = {"from": self.sender, "to": self.to, "subject": subject, "text": text, "html": page}
        if attachments:
            body["attachments"] = attachments
        try:
            r = self.client.post(URL, headers={"Idempotency-Key": key}, json=body)
        except httpx.HTTPError as e:
            log.error("case report not sent: %s", type(e).__name__)
            return False
        if not r.is_success:
            log.error("case report refused: status=%s%s", r.status_code,
                      why(r.status_code))
        return r.is_success


def get_reporter(settings: Settings) -> Reporter | None:
    known = [*(settings.case_report_email or "").split(","), settings.supervisor_email or "", settings.officer_email or ""]
    to = list(dict.fromkeys(a.strip() for a in known if a.strip() and not is_placeholder(a)))  # RULE-9
    how = way(settings)
    return Reporter(how[0], how[1], to, how[2]) if how and to else None


def retry_failed(engine) -> None:
    """At the start of the server: what could not be sent gets its tries back, since somebody may have put the mail right."""
    with Session(engine) as session:
        for row in session.exec(select(CaseReport).where(CaseReport.sent.is_(False), CaseReport.tries > 0)):
            row.tries = 0
            session.add(row)
        session.commit()


def send_due(app) -> int:
    """Email the report of every case closed in the last day that has not had it yet. Returns how many went out."""
    st, sent = app.state, 0
    if getattr(st, "reporter", None) is None:
        return 0
    with _lock, Session(st.engine) as session:
        now = _aware(st.clock.now())
        for g in session.exec(select(Grievance).where(Grievance.status == GrievanceStatus.CLOSED, Grievance.closed_at.is_not(None)).order_by(Grievance.id)).all():
            closed = _aware(g.closed_at)
            if now - closed > KEEP_TRYING:
                continue
            row = session.get(CaseReport, (g.id, closed.isoformat())) or CaseReport(grievance_id=g.id, closed_at=closed.isoformat())
            if row.sent or row.tries >= MAX_TRIES:
                continue
            row.tries += 1
            try:
                subject, parts = build(session, st.domain, g)
                photos = _photos(session, st.settings, g)
                text, page = report_page.page(session, st.domain, g, photos)
                row.sent = st.reporter.send(hashlib.sha256(f"{g.id}|{row.closed_at}".encode()).hexdigest(), subject, text, page, [*photos, full_record(g.id, subject, parts)])
            except Exception:  # a report must never undo or block the closing itself
                log.exception("case report could not be built")
            session.add(row)
            if not row.sent and row.tries == MAX_TRIES:
                session.add(Alert(kind="report_failed", grievance_id=g.id, tier="High", created_at=now, message=f"The final report of {g.id} could not be sent by email. Check the mail settings and restart the server."))
            log_ai(SimpleNamespace(session=session, now=lambda: now), tool=TOOL, record_id=g.id, decision="REPORT_SENT" if row.sent else "REPORT_FAILED",
                   confidence=1.0, summary=f"final case report by email, try {row.tries} of {MAX_TRIES}", policy_rule=None)
            session.commit()
            sent += row.sent
    return sent
