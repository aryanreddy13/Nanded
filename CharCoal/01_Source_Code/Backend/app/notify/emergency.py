"""Emergency alerts to the ambulance and police addresses in `.env`, by email (Gmail or Resend, gmail.py).

An alert goes out the moment life-threatening words are heard, before any question is asked. It carries what is known so
far; the name, number or location can follow as an update. These details go only into the email: nothing here stores or
logs them (RULE-6). A send can fail, so the citizen is always shown 108 and 112 as well."""
import base64
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import httpx
import yaml
from sqlmodel import Session, func, select

from app.agents.places import nearest_taluka, place_text
from app.config import REPO_ROOT, Settings
from app.db.models import EmergencyAlert
from app.domain.models import DomainConfig
from app.notify.channels import is_placeholder
from app.notify.gmail import way, why

log = logging.getLogger("nyaya.emergency")

URL = "https://api.resend.com/emails"
IST = timezone(timedelta(hours=5, minutes=30))
PER_SESSION = 4  # the alert and a few updates
PER_HOUR = 30  # all sessions together, so that nobody can flood the services


_LETTER = r"[\w\u0900-\u0963\u0970-\u097f]"  # \w alone leaves out the vowel signs of Hindi and Marathi


@lru_cache
def _phrases() -> tuple[re.Pattern, re.Pattern, re.Pattern]:
    """Phrases for a danger to life, single emergency words, and general phrases in which such a word means nothing."""
    rules = yaml.safe_load((REPO_ROOT / "config" / "intake_rules.yaml").read_text(encoding="utf-8")) or {}

    def any_of(key: str, end: str = "") -> re.Pattern:
        words = sorted((str(w).lower() for w in rules.get(key) or []), key=len, reverse=True)
        return re.compile("|".join(rf"(?<!{_LETTER}){re.escape(w)}{end}" for w in words) or r"(?!)")

    return any_of("immediate_help"), any_of("emergency_keywords", rf"(?!{_LETTER})"), any_of("no_alert_phrases")


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("\u2019", "'"))


def needs_help_now(text: str) -> bool:
    """Words for a danger to life right now: nothing is asked and no model is waited for."""
    return bool(_phrases()[0].search(_plain(text)))


def is_emergency(text: str) -> bool:
    """The services are alerted without asking the citizen. Also for single words ("bleeding") that still need sorting."""
    _, words, general = _phrases()
    return needs_help_now(text) or bool(words.search(general.sub(" ", _plain(text))))


@dataclass
class Report:
    words: str  # already redacted
    english: str = ""
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    taluka: str | None = None
    name: str = ""
    phone: str = ""
    sos_type: str = ""
    photo_jpeg: bytes | None = None


class Mailer:
    def __init__(self, key: str, sender: str, to: dict[str, str], transport: httpx.BaseTransport | None = None):
        self.sender, self.to = sender, to
        self.client = httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=6.0, transport=transport)

    def _send(self, item: tuple[str, str], subject: str, text: str, attachments: list[dict[str, str]] | None = None) -> str | None:
        service, address = item
        key = uuid.uuid4().hex  # the same for both tries, so that a slow first try is not sent twice
        payload: dict = {"from": self.sender, "to": [address], "subject": subject, "text": text}
        if attachments:
            payload["attachments"] = attachments
        for _ in range(2):
            try:
                r = self.client.post(URL, headers={"Idempotency-Key": key}, json=payload)
            except httpx.HTTPError as e:
                log.error("emergency alert to %s failed: %s", service, type(e).__name__)
                continue
            if r.is_success:
                return service
            log.error("emergency alert to %s refused: status=%s%s", service, r.status_code,
                      why(r.status_code))
            if r.status_code < 500:
                break
        return None

    def send(self, subject: str, text: str, attachments: list[dict[str, str]] | None = None) -> list[str]:
        """The services whose alert the mail service accepted."""
        with ThreadPoolExecutor(max_workers=len(self.to)) as pool:
            return [s for s in pool.map(lambda i: self._send(i, subject, text, attachments), self.to.items()) if s]


def get_mailer(settings: Settings) -> Mailer | None:
    to = {s: a.strip() for s, a in (("ambulance", settings.emergency_ambulance_email), ("police", settings.emergency_police_email))
          if a and a.strip() and not is_placeholder(a)}  # RULE-9
    how = way(settings)
    return Mailer(how[0], how[1], to, how[2]) if how and to else None


def message(r: Report, domain: DomainConfig, update: bool, cancel: bool = False) -> tuple[str, str]:
    here = nearest_taluka(r.lat, r.lon, domain) if r.lat is not None and r.lon is not None else None
    place = place_text(here or r.taluka, None, domain, "en")
    now = datetime.now(IST)
    if cancel:
        lines = [
            "CANCELLATION: The citizen marked the SOS alert sent a moment ago through Nyaya Setu as SENT BY MISTAKE.",
            "", f"Time: {now:%d %B %Y, %H:%M} IST",
            f"Place: {(place + (' (nearest town to the phone)' if here else '')) or 'not known'}",
            "", "Please disregard the earlier SOS alert unless the citizen contacts 108/112 directly.",
        ]
        return f"CANCELLED (Sent by mistake): EMERGENCY{': ' + place if place else ''}", "\n".join(lines)
    lines = [
        "A citizen reported a possible danger to life through Nyaya Setu." if not update else "More details about an emergency reported a moment ago through Nyaya Setu.",
        "", f"Time: {now:%d %B %Y, %H:%M} IST", f"What they said: {r.words or 'One-tap SOS emergency'}"]
    if r.sos_type:
        lines.append(f"Type: {r.sos_type}")
    if r.english and r.english != r.words:
        lines.append(f"In English: {r.english}")
    lines.append(f"Name: {r.name or 'not given'}")
    lines.append(f"Phone: {r.phone or 'not given'}")
    lines.append(f"Place: {(place + (' (nearest town to the phone)' if here else '')) or 'not known'}")
    if r.lat is not None and r.lon is not None:
        lines.append(f"Exact location: https://www.google.com/maps?q={r.lat:.6f},{r.lon:.6f}"
                     + (f" (within about {round(r.accuracy_m)} m)" if r.accuracy_m else ""))
    else:
        lines.append("Exact location: not available")
    lines += ["", "This alert was sent automatically and has not been checked by a person. The citizen was also told to call 108 or 112."]
    subject = f"{'UPDATE: ' if update else ''}EMERGENCY reported{': ' + place if place else ''}"
    return subject, "\n".join(lines)


def _attachments(r: Report) -> list[dict[str, str]] | None:
    if not r.photo_jpeg:
        return None
    return [{"filename": "sos-photo.jpg", "content": base64.b64encode(r.photo_jpeg).decode("ascii")}]


def alert_with_id(session: Session, mailer: Mailer | None, domain: DomainConfig, session_id: str, r: Report,
                  kind: str = "emergency") -> tuple[str, list[str], int | None]:
    """Send the alert, or an update to it. Returns (state, services reached, alert_id)."""
    if mailer is None:
        log.error("emergency reported, but alerts are not set up (RESEND_API_KEY and the EMERGENCY_* addresses)")
        return "off", [], None
    mine = session.exec(select(EmergencyAlert).where(
        EmergencyAlert.session_id == session_id,
        (EmergencyAlert.kind == None) | (EmergencyAlert.kind != "sos_cancel"),  # noqa: E711
    )).all()
    recent = session.exec(select(func.count()).select_from(EmergencyAlert).where(
        EmergencyAlert.created_at >= datetime.now(timezone.utc) - timedelta(hours=1),
        (EmergencyAlert.kind == None) | (EmergencyAlert.kind != "sos_cancel"),  # noqa: E711
    )).one()
    reached = sorted({s for a in mine for s in a.sent_to.split(",") if s})
    if len(mine) >= PER_SESSION or recent >= PER_HOUR:
        log.error("emergency alert not sent: limit reached")
        last_sent = next((a.id for a in reversed(mine) if a.state == "sent"), None)
        return ("sent", reached, last_sent) if reached else ("failed", [], None)
    subj, text = message(r, domain, update=bool(reached))
    sent = mailer.send(subj, text, attachments=_attachments(r))
    row = EmergencyAlert(session_id=session_id, state="sent" if sent else "failed", sent_to=",".join(sent), kind=kind, cancelled=False)
    session.add(row)
    session.commit()
    session.refresh(row)
    return ("sent", sorted({*reached, *sent}), row.id) if sent else ("failed", reached, row.id)


def alert(session: Session, mailer: Mailer | None, domain: DomainConfig, session_id: str, r: Report) -> tuple[str, list[str]]:
    """Send the alert, or an update to it. Returns ("sent" | "failed" | "off", services reached)."""
    state, sent, _ = alert_with_id(session, mailer, domain, session_id, r, kind="emergency")
    return state, sent


def cancel_alert(session: Session, mailer: Mailer | None, domain: DomainConfig, session_id: str,
                 alert_id: int | None = None, lat: float | None = None, lon: float | None = None) -> tuple[str, list[str], int | None]:
    """Cancel one sent SOS alert ("Sent by mistake"). Never blocked by rate limits; allowed once per sent alert; keeps record."""
    if alert_id is not None:
        target = session.get(EmergencyAlert, alert_id)
        if target is None or target.session_id != session_id or target.state != "sent" or target.kind == "sos_cancel":
            return "not_found", [], None
    else:
        target = session.exec(select(EmergencyAlert).where(
            EmergencyAlert.session_id == session_id,
            EmergencyAlert.state == "sent",
            (EmergencyAlert.kind == None) | (EmergencyAlert.kind != "sos_cancel"),  # noqa: E711
        ).order_by(EmergencyAlert.id.desc())).first()
        if target is None:
            return "not_found", [], None
    if target.cancelled:
        return "already_cancelled", [], target.id
    if mailer is None:
        return "off", [], target.id
    subj, text = message(Report(words="", lat=lat, lon=lon), domain, update=True, cancel=True)
    sent = mailer.send(subj, text)
    if not sent:
        return "failed", [], target.id
    target.cancelled = True
    session.add(target)
    session.add(EmergencyAlert(session_id=session_id, state="cancelled", sent_to=",".join(sent), kind="sos_cancel", cancelled=True))
    session.commit()
    return "cancelled", sent, target.id


def already(session: Session, session_id: str) -> tuple[str, list[str]] | None:
    """What came of the alert sent earlier in this conversation, if there was one."""
    mine = session.exec(select(EmergencyAlert).where(EmergencyAlert.session_id == session_id)).all()
    reached = sorted({s for a in mine for s in a.sent_to.split(",") if s})
    return None if not mine else ("sent", reached) if reached else ("failed", [])
