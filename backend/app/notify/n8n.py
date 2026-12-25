"""n8n test webhooks (RULE-9): only local n8n hosts and `webhook-test` paths. The outbox table stays the record of
every notification; the dispatcher forwards committed rows to n8n and marks the accepted ones `delivered`. The payload
carries the redacted body only (RULE-6), and no text at all for confidential cases."""
import logging
import re
import threading
from urllib.parse import urlparse

import httpx
from sqlalchemy import Engine, func
from sqlmodel import Session, select

from app.db.models import Grievance, OutboxMessage
from app.notify.channels import UnsafeRecipient, is_placeholder
from app.privacy.redact import redact

log = logging.getLogger(__name__)
ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "n8n"})
WORKFLOWS = {"Critical": "critical_ivr", "High": "high_whatsapp", "Medium": "medium_whatsapp", "Low": "low_digest"}
CONFIDENTIAL = "There is an update on a confidential case. Open Nyaya Setu to see it."


def workflow_for(tier: str) -> str:
    return WORKFLOWS.get(tier, WORKFLOWS["Low"])


class N8nClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None, timeout_s: float = 5.0):
        u = urlparse(base_url)
        if u.scheme not in ("http", "https") or (u.hostname or "") not in ALLOWED_HOSTS or \
                not u.path.rstrip("/").endswith("webhook-test"):
            raise UnsafeRecipient(f"n8n base must be a local test webhook (host in {sorted(ALLOWED_HOSTS)}, "
                                  f"path .../webhook-test); refused")
        self.base = base_url.rstrip("/")
        self.client = httpx.Client(transport=transport, timeout=timeout_s)

    def post(self, tier: str, payload: dict) -> bool:
        workflow = workflow_for(tier)
        assert re.fullmatch(r"[a-z_]+", workflow)
        try:
            r = self.client.post(f"{self.base}/{workflow}", json=payload)
        except httpx.HTTPError as e:
            log.warning("n8n %s unreachable (%s); kept in the mock outbox", workflow, type(e).__name__)
            return False
        if r.status_code >= 400:
            log.warning("n8n %s returned %s; kept in the mock outbox", workflow, r.status_code)
        return r.status_code < 400


class OutboxDispatcher:
    """Forwards each message created after startup once. Runs on its own thread, so a slow or stopped n8n never
    delays a request, and a rolled-back action never notifies anyone."""

    def __init__(self, engine: Engine, client: N8nClient, interval_s: float = 2.0):
        self.engine, self.client, self.interval_s = engine, client, interval_s
        with Session(engine) as s:
            self.last_id = s.exec(select(func.max(OutboxMessage.id))).one() or 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="n8n-dispatcher", daemon=True)

    def _pending(self) -> list[tuple[int, str, dict]]:
        out = []
        with Session(self.engine) as s:
            for m in s.exec(select(OutboxMessage).where(OutboxMessage.id > self.last_id).order_by(OutboxMessage.id)):
                self.last_id = m.id
                if is_placeholder(m.recipient_ref):
                    continue
                g = s.get(Grievance, m.grievance_id) if m.grievance_id else None
                hidden = g is not None and (g.sensitive or g.category_id is None)  # uncategorised could be sensitive
                out.append((m.id, m.tier, {
                    "template": m.template, "body_redacted": CONFIDENTIAL if hidden else redact(m.body_redacted).text,
                    "tier": m.tier, "grievance_id": m.grievance_id, "channel": m.channel,
                    "recipient_ref": m.recipient_ref}))
        return out

    def dispatch_once(self) -> None:
        for row_id, tier, payload in self._pending():
            if self._stop.is_set():
                return
            if self.client.post(tier, payload):  # no database lock is held during the HTTP call
                with Session(self.engine) as s:
                    m = s.get(OutboxMessage, row_id)
                    if m is not None:
                        m.delivered = True
                        s.add(m)
                        s.commit()

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            try:
                self.dispatch_once()
            except Exception:  # never kill the loop
                log.exception("n8n dispatch failed")

    def start(self) -> "OutboxDispatcher":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=6)


def start_dispatcher(engine: Engine, settings) -> OutboxDispatcher | None:
    if not settings.n8n_enabled:
        return None
    return OutboxDispatcher(engine, N8nClient(settings.n8n_webhook_base)).start()
