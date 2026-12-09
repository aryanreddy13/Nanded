"""n8n test-webhook channel (RULE-9): only local n8n hosts and `webhook-test` paths; any failure falls back to the
mock outbox with delivered=False. The payload carries the redacted body only (RULE-6)."""
import logging
import re
from urllib.parse import urlparse

import httpx
from sqlmodel import Session

from app.db.models import OutboxMessage
from app.notify.channels import OutgoingMessage, UnsafeRecipient
from app.privacy.redact import redact

log = logging.getLogger(__name__)
ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "n8n"})
WORKFLOWS = {"Critical": "critical_ivr", "High": "high_whatsapp", "Medium": "medium_whatsapp", "Low": "low_digest"}


def workflow_for(tier: str) -> str:
    return WORKFLOWS.get(tier, WORKFLOWS["Low"])


class N8nChannel:
    mock = False  # a real HTTP call: the Notifier refuses placeholder recipients before reaching it

    def __init__(self, base_url: str, session: Session, transport: httpx.BaseTransport | None = None,
                 timeout_s: float = 5.0):
        u = urlparse(base_url)
        if u.scheme not in ("http", "https") or (u.hostname or "") not in ALLOWED_HOSTS or \
                not u.path.rstrip("/").endswith("webhook-test"):
            raise UnsafeRecipient(f"n8n base must be a local test webhook (host in {sorted(ALLOWED_HOSTS)}, "
                                  f"path .../webhook-test); refused")
        self.base = base_url.rstrip("/")
        self.session = session
        self.client = httpx.Client(transport=transport, timeout=timeout_s)

    def send(self, msg: OutgoingMessage) -> None:
        body = redact(msg.body).text
        workflow = workflow_for(msg.tier)
        assert re.fullmatch(r"[a-z_]+", workflow)
        delivered = False
        try:
            r = self.client.post(f"{self.base}/{workflow}", json={
                "template": msg.template, "body_redacted": body, "tier": msg.tier, "grievance_id": msg.grievance_id,
                "channel": msg.channel, "recipient_ref": msg.recipient_ref})
            delivered = r.status_code < 400
            if not delivered:
                log.warning("n8n %s returned %s; recorded in mock outbox", workflow, r.status_code)
        except httpx.HTTPError as e:
            log.warning("n8n %s unreachable (%s); recorded in mock outbox", workflow, type(e).__name__)
        self.session.add(OutboxMessage(channel=msg.channel, recipient_ref=msg.recipient_ref, template=msg.template,
                                       body_redacted=body, grievance_id=msg.grievance_id, tier=msg.tier,
                                       delivered=delivered))
