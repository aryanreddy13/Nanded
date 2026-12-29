"""Phones the supervisor about a confidential case through PagerDuty (Events API v2).

PagerDuty calls whoever is on call and goes on until somebody answers. It is told the case number, department, priority
and deadline, and nothing of what the citizen wrote, where, or what it is about (RULE-6)."""
import logging
from datetime import timezone

import httpx

from app.config import Settings
from app.db.models import Grievance
from app.domain.models import DomainConfig

log = logging.getLogger("nyaya.pager")
URL = "https://events.pagerduty.com/v2/enqueue"


class Pager:
    def __init__(self, key: str, transport: httpx.BaseTransport | None = None):
        self.key = key
        self.client = httpx.Client(timeout=8.0, transport=transport)

    def _post(self, body: dict) -> bool:
        for _ in range(2):  # the same dedup_key both times, so a slow first try never rings twice
            try:
                r = self.client.post(URL, json={"routing_key": self.key, **body})
            except httpx.HTTPError as e:
                log.error("PagerDuty not reachable: %s", type(e).__name__)
                continue
            if r.is_success:
                return True
            log.error("PagerDuty refused: status=%s", r.status_code)
            if r.status_code < 500 and r.status_code != 429:
                return False
        return False

    def call(self, g: Grievance, domain: DomainConfig) -> bool:
        """Start ringing. One incident per case."""
        dep = domain.departments.get(g.department_id or "")
        due = g.due_at if g.due_at.tzinfo else g.due_at.replace(tzinfo=timezone.utc)
        return self._post({"event_action": "trigger", "dedup_key": f"nyaya-setu:{g.id}", "payload": {
            "summary": f"{'Emergency. ' if g.emergency else ''}Confidential case {g.id} needs a supervisor now",
            "source": "nyaya-setu", "severity": "critical",
            "custom_details": {"case": g.id, "department": dep.department_name if dep else "not set", "priority": g.priority,
                               "due": due.isoformat(), **({"rework_due": g.rework_due_at.isoformat()} if g.rework_due_at else {}), "next": "Log in to Nyaya Setu and open Review"}}})

    def answered(self, g: Grievance) -> bool:
        """An officer has the case now, so the phone may stop."""
        return self._post({"event_action": "acknowledge", "dedup_key": f"nyaya-setu:{g.id}"})


def get_pager(settings: Settings) -> Pager | None:
    key = (settings.pagerduty_routing_key or "").strip()
    return Pager(key) if key else None
