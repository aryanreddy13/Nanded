"""LangGraph notification subgraph & serialized dispatcher.

Reads committed `OutboxMessage` rows, keeps each row's configured channel (no rerouting, no extra rows),
selects tier metadata, delivers through mock channels (`RULE-9`), enforces `RULE-6` redaction + confidential
suppression, retries up to `MAX_ATTEMPTS` (3) before marking `failed=True`, and logs `AI_SYSTEM` ledger + masked
Langfuse spans. A single dispatcher and lock serialise graph, scheduler/watchdog, and background worker runs.
"""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import Engine, update
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.db.models import Grievance, OutboxMessage, utcnow
from app.notify.channels import MockDeliveryChannel, UnsafeRecipient, is_placeholder
from app.observability.tracing import span
from app.privacy.redact import redact

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
RECORD_TRIES = 6  # each waits as long as the database connection does
CLAIM = timedelta(minutes=5)  # after that a message whose server died while sending is sent by another one
CONFIDENTIAL = "There is an update on a confidential case. Open Nyaya Setu to see it."
TIER_ROUTES = {
    "Critical": "critical_ivr",
    "High": "high_whatsapp",
    "Medium": "medium_whatsapp",
    "Low": "low_digest",
}


class NotifyState(TypedDict, total=False):
    grievance_id: str | None
    pending_ids: list[int]
    idx: int
    current_id: int | None
    channel: str
    tier: str
    tier_route: str
    recipient_ref: str
    payload: dict[str, Any]
    attempt: int
    succeeded: bool
    error: str | None
    sent: int
    failed_count: int


def tier_route_for(tier: str) -> str:
    return TIER_ROUTES.get(tier, TIER_ROUTES["Low"])


def build_notify_graph(session: Session, channels: dict[str, Any] | None = None, now_fn=utcnow):
    default_mock = MockDeliveryChannel()
    registry = channels or {}

    def read_outbox(state: NotifyState) -> NotifyState:
        gid = state.get("grievance_id")
        q = (
            select(OutboxMessage.id)
            .where(
                OutboxMessage.delivered == False,  # noqa: E712
                (OutboxMessage.failed == None) | (OutboxMessage.failed == False),  # noqa: E711,E712
                (OutboxMessage.attempts == None) | (OutboxMessage.attempts < MAX_ATTEMPTS),  # noqa: E711
            )
            .order_by(OutboxMessage.id)
        )
        if gid:
            q = q.where(OutboxMessage.grievance_id == gid)
        ids = [int(i) for i in session.exec(q).all() if i is not None]
        return {"pending_ids": ids, "idx": 0, "sent": 0, "failed_count": 0}

    def pick_channel(state: NotifyState) -> NotifyState:
        ids = state.get("pending_ids") or []
        idx = state.get("idx", 0)
        row = session.get(OutboxMessage, ids[idx]) if idx < len(ids) else None
        if row is None or row.delivered or row.failed or (row.attempts or 0) >= MAX_ATTEMPTS:
            return {"current_id": None, "succeeded": False, "error": None}
        now = utcnow()  # of several servers only one may send it
        mine = session.connection().execute(update(OutboxMessage).where(
            OutboxMessage.id == row.id, OutboxMessage.delivered.is_(False), OutboxMessage.claimed_at.is_(None) | (OutboxMessage.claimed_at < now - CLAIM)).values(claimed_at=now))
        session.commit()
        if mine.rowcount != 1:
            return {"current_id": None, "succeeded": False, "error": None}
        g = session.get(Grievance, row.grievance_id) if row.grievance_id else None
        hidden = g is not None and (g.sensitive or g.category_id is None)
        body = CONFIDENTIAL if hidden else redact(row.body_redacted).text
        # Keep the channel already set on the outbox row; never reroute or enqueue extra rows.
        payload = {
            "id": row.id,
            "channel": row.channel,
            "tier": row.tier,
            "tier_route": tier_route_for(row.tier),
            "template": row.template,
            "body_redacted": body,
            "grievance_id": row.grievance_id,
            "recipient_ref": row.recipient_ref,
        }
        return {
            "current_id": row.id,
            "channel": row.channel,
            "tier": row.tier,
            "tier_route": tier_route_for(row.tier),
            "recipient_ref": row.recipient_ref,
            "payload": payload,
            "attempt": row.attempts or 0,
            "succeeded": False,
            "error": None,
        }

    def send_mock(state: NotifyState) -> NotifyState:
        channel = state["channel"]
        recipient = state["recipient_ref"]
        attempt = state.get("attempt", 0) + 1
        sender = registry.get(channel, default_mock)
        payload = state["payload"]
        with span("notify.send_mock", input={"channel": channel, "tier": state.get("tier"), "attempt": attempt,
                                            "grievance_id": payload.get("grievance_id")},
                  trace_key=payload.get("grievance_id")):
            try:
                if not getattr(sender, "mock", False) and is_placeholder(recipient):
                    log.warning("refused to contact placeholder recipient on %s (RULE-9)", channel)
                    raise UnsafeRecipient(f"placeholder recipient on a non-mock channel: {channel}")
                sender.deliver(payload)
                return {"succeeded": True, "attempt": attempt, "error": None}
            except Exception as e:
                err = redact(f"{type(e).__name__}: {e}").text[:200]
                log.warning("notify send_mock failed (channel=%s attempt=%d/%d): %s", channel, attempt, MAX_ATTEMPTS, err)
                return {"succeeded": False, "attempt": attempt, "error": err}

    def mark_result(state: NotifyState) -> NotifyState:
        """The message is out: record it even when another server keeps the database busy, or it would be sent again."""
        for left in reversed(range(RECORD_TRIES)):
            try:
                return record_result(state)
            except OperationalError as e:
                session.rollback()
                if "locked" not in str(e).lower() or not left:
                    raise
                time.sleep(0.2)
        raise RuntimeError("unreachable")

    def record_result(state: NotifyState) -> NotifyState:
        idx = state.get("idx", 0) + 1
        sent = state.get("sent", 0)
        failed_count = state.get("failed_count", 0)
        cid = state.get("current_id")
        if cid is None:
            return {"idx": idx}
        row = session.get(OutboxMessage, cid)
        if row is not None and not row.delivered:
            at = now_fn()
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            attempts = state.get("attempt", 1)
            row.attempts = attempts
            deps = SimpleNamespace(session=session, now=lambda: at)
            if state.get("succeeded"):
                row.delivered = True
                row.failed = False
                row.last_error = None
                row.delivered_at = at
                sent += 1
                log_ai(deps, tool="notify_dispatch", record_id=row.grievance_id or f"outbox:{row.id}",
                       decision="DELIVERED", confidence=1.0, policy_rule="RULE-9",
                       summary=f"{row.channel} ({row.tier}/{state.get('tier_route')}) delivered (mock)")
            else:
                row.delivered = False
                row.last_error = state.get("error") or "delivery failed"
                if attempts >= MAX_ATTEMPTS:
                    row.failed = True
                    failed_count += 1
                    log_ai(deps, tool="notify_dispatch", record_id=row.grievance_id or f"outbox:{row.id}",
                           decision="DELIVERY_FAILED", confidence=0.0, policy_rule="RULE-9",
                           summary=f"{row.channel} ({row.tier}) failed after {attempts} attempts")
            session.add(row)
            session.commit()
        return {"idx": idx, "sent": sent, "failed_count": failed_count}

    def after_read(state: NotifyState) -> str:
        return "pick_channel" if state.get("pending_ids") else END

    def after_pick(state: NotifyState) -> str:
        return "mark_result" if state.get("current_id") is None else "send_mock"

    def after_send(state: NotifyState) -> str:
        if state.get("succeeded"):
            return "mark_result"
        if state.get("attempt", 0) < MAX_ATTEMPTS:
            return "send_mock"
        return "mark_result"

    def after_mark(state: NotifyState) -> str:
        return "pick_channel" if state.get("idx", 0) < len(state.get("pending_ids") or []) else END

    graph = StateGraph(NotifyState)
    for name, fn in [("read_outbox", read_outbox), ("pick_channel", pick_channel),
                     ("send_mock", send_mock), ("mark_result", mark_result)]:
        graph.add_node(name, fn)
    graph.set_entry_point("read_outbox")
    graph.add_conditional_edges("read_outbox", after_read, {"pick_channel": "pick_channel", END: END})
    graph.add_conditional_edges("pick_channel", after_pick, {"send_mock": "send_mock", "mark_result": "mark_result"})
    graph.add_conditional_edges("send_mock", after_send, {"send_mock": "send_mock", "mark_result": "mark_result"})
    graph.add_conditional_edges("mark_result", after_mark, {"pick_channel": "pick_channel", END: END})
    return graph.compile()


class NotifyDispatcher:
    """Single serialised dispatcher shared by the agent graph, watchdog/scheduler timer, and background worker."""

    def __init__(self, engine: Engine, channels: dict[str, Any] | None = None):
        self.engine = engine
        self.channels = channels or {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def dispatch_once(self, grievance_id: str | None = None, now_fn=utcnow) -> dict[str, Any]:
        with self._lock, Session(self.engine) as session:
            with span("notify.dispatch_once", input={"grievance_id": grievance_id}, trace_key=grievance_id):
                res = build_notify_graph(session, channels=self.channels, now_fn=now_fn).invoke(
                    {"grievance_id": grievance_id}
                )
                return {
                    "pending": len(res.get("pending_ids") or []),
                    "sent": res.get("sent", 0),
                    "failed": res.get("failed_count", 0),
                }

    def trigger(self, grievance_id: str | None = None) -> None:
        """Non-blocking signal for the background worker; never delays citizen or officer requests."""
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=2.0)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.dispatch_once()
            except Exception:
                log.exception("langgraph notify dispatch failed")

    def start(self) -> "NotifyDispatcher":
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="notify-graph-dispatcher", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


def trigger_notify(source: Any, grievance_id: str | None = None) -> None:
    """Safely trigger non-blocking outbox dispatch from a Request, FastAPI app, Deps, or NotifyDispatcher."""
    if hasattr(source, "trigger"):
        source.trigger(grievance_id)
        return
    app = getattr(source, "app", source)
    state = getattr(app, "state", app)
    dispatcher = getattr(state, "notify_dispatcher", None)
    if dispatcher is not None and hasattr(dispatcher, "trigger"):
        dispatcher.trigger(grievance_id)
