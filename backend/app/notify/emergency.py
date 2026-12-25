"""Emergency alerts to the ambulance and police addresses in `.env`, by email through Resend.

An alert goes out the moment life-threatening words are heard, before any question is asked. It carries what is known so
far; the name, number or location can follow as an update. These details go only into the email: nothing here stores or
logs them (RULE-6). A send can fail, so the citizen is always shown 108 and 112 as well."""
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

log = logging.getLogger("nyaya.emergency")

URL = "https://api.resend.com/emails"
IST = timezone(timedelta(hours=5, minutes=30))
PER_SESSION = 4  # the alert and a few updates
PER_HOUR = 30  # all sessions together, so that nobody can flood the services


@lru_cache
def _phrases() -> re.Pattern:
    rules = yaml.safe_load((REPO_ROOT / "config" / "intake_rules.yaml").read_text(encoding="utf-8")) or {}
    words = sorted((str(w).lower() for w in rules.get("immediate_help") or []), key=len, reverse=True)
    return re.compile("|".join(rf"(?<!\w){re.escape(w)}" for w in words) or r"(?!)")


def needs_help_now(text: str) -> bool:
    """Words for a danger to life right now. Weaker words ("pain") only bring up the warning."""
    return bool(_phrases().search(re.sub(r"\s+", " ", text.lower().replace("\u2019", "'"))))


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


class Mailer:
    def __init__(self, key: str, sender: str, to: dict[str, str], transport: httpx.BaseTransport | None = None):
        self.sender, self.to = sender, to
        self.client = httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=6.0, transport=transport)

    def _send(self, item: tuple[str, str], subject: str, text: str) -> str | None:
        service, address = item
        key = uuid.uuid4().hex  # the same for both tries, so that a slow first try is not sent twice
        for _ in range(2):
            try:
                r = self.client.post(URL, headers={"Idempotency-Key": key},
                                     json={"from": self.sender, "to": [address], "subject": subject, "text": text})
            except httpx.HTTPError as e:
                log.error("emergency alert to %s failed: %s", service, type(e).__name__)
                continue
            if r.is_success:
                return service
            log.error("emergency alert to %s refused: status=%s%s", service, r.status_code,
                      " (verify a domain at resend.com/domains to reach addresses other than your own)" if r.status_code == 403 else "")
            if r.status_code < 500:
                break
        return None

    def send(self, subject: str, text: str) -> list[str]:
        """The services whose alert the mail service accepted."""
        with ThreadPoolExecutor(max_workers=len(self.to)) as pool:
            return [s for s in pool.map(lambda i: self._send(i, subject, text), self.to.items()) if s]


def get_mailer(settings: Settings) -> Mailer | None:
    to = {s: a.strip() for s, a in (("ambulance", settings.emergency_ambulance_email), ("police", settings.emergency_police_email))
          if a and a.strip() and not is_placeholder(a)}  # RULE-9
    return Mailer(settings.resend_api_key, settings.emergency_from, to) if settings.resend_api_key and to else None


def message(r: Report, domain: DomainConfig, update: bool) -> tuple[str, str]:
    here = nearest_taluka(r.lat, r.lon, domain) if r.lat is not None and r.lon is not None else None
    place = place_text(here or r.taluka, None, domain, "en")
    now = datetime.now(IST)
    lines = [
        "A citizen reported a possible danger to life through Nyaya Setu." if not update else "More details about an emergency reported a moment ago through Nyaya Setu.",
        "", f"Time: {now:%d %B %Y, %H:%M} IST", f"What they said: {r.words or 'nothing yet'}"]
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


def alert(session: Session, mailer: Mailer | None, domain: DomainConfig, session_id: str, r: Report) -> tuple[str, list[str]]:
    """Send the alert, or an update to it. Returns ("sent" | "failed" | "off", services reached)."""
    if mailer is None:
        log.error("emergency reported, but alerts are not set up (RESEND_API_KEY and the EMERGENCY_* addresses)")
        return "off", []
    mine = session.exec(select(EmergencyAlert).where(EmergencyAlert.session_id == session_id)).all()
    recent = session.exec(select(func.count()).select_from(EmergencyAlert).where(
        EmergencyAlert.created_at >= datetime.now(timezone.utc) - timedelta(hours=1))).one()
    reached = sorted({s for a in mine for s in a.sent_to.split(",") if s})
    if len(mine) >= PER_SESSION or recent >= PER_HOUR:
        log.error("emergency alert not sent: limit reached")
        return ("sent", reached) if reached else ("failed", [])
    sent = mailer.send(*message(r, domain, update=bool(reached)))
    session.add(EmergencyAlert(session_id=session_id, state="sent" if sent else "failed", sent_to=",".join(sent)))
    session.commit()
    return ("sent", sorted({*reached, *sent})) if sent else ("failed", reached)


def already(session: Session, session_id: str) -> tuple[str, list[str]] | None:
    """What came of the alert sent earlier in this conversation, if there was one."""
    mine = session.exec(select(EmergencyAlert).where(EmergencyAlert.session_id == session_id)).all()
    reached = sorted({s for a in mine for s in a.sent_to.split(",") if s})
    return None if not mine else ("sent", reached) if reached else ("failed", [])
