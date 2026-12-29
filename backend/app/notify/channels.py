"""Notification channels. Only mock channels (outbox table + LangGraph mock dispatcher) are allowed (RULE-9).
Bodies are redacted before they are stored; placeholder recipients are never dialled by a real channel."""
import logging
from typing import Any, Literal, Protocol

from pydantic import BaseModel
from sqlmodel import Session

from app.core.dates import ist
from app.db.models import OutboxMessage
from app.privacy.redact import redact

log = logging.getLogger(__name__)
ChannelName = Literal["email", "whatsapp", "sms", "ivr", "webhook"]


class UnsafeRecipient(Exception):
    pass


class OutgoingMessage(BaseModel):
    channel: ChannelName
    recipient_ref: str
    template: str
    body: str
    grievance_id: str
    tier: str = "Low"


class Channel(Protocol):
    mock: bool

    def send(self, msg: OutgoingMessage) -> None: ...


class DeliveryChannel(Protocol):
    mock: bool

    def deliver(self, payload: dict[str, Any]) -> None: ...


class MockChannel:
    mock = True

    def __init__(self, session: Session):
        self.session = session

    def send(self, msg: OutgoingMessage) -> None:
        self.session.add(OutboxMessage(channel=msg.channel, recipient_ref=msg.recipient_ref, template=msg.template,
                                       body_redacted=redact(msg.body).text, grievance_id=msg.grievance_id, tier=msg.tier))


class MockDeliveryChannel:
    """In-process mock delivery sink used by the LangGraph notification subgraph (RULE-9)."""
    mock = True

    def __init__(self):
        self.delivered: list[dict[str, Any]] = []

    def deliver(self, payload: dict[str, Any]) -> None:
        self.delivered.append(payload)


def is_placeholder(recipient: str) -> bool:
    r = recipient.strip()
    return r.lower().endswith(".invalid") or r.upper().startswith("MOCK-WEBHOOK-")


class Notifier:
    def __init__(self, session: Session, channels: dict[str, Channel] | None = None):
        self.session = session
        self.default = MockChannel(session)
        self.channels = channels or {}

    @classmethod
    def mock(cls, session: Session) -> "Notifier":
        return cls(session)

    def send(self, msg: OutgoingMessage) -> None:
        channel = self.channels.get(msg.channel, self.default)
        if not getattr(channel, "mock", False) and is_placeholder(msg.recipient_ref):
            log.warning("refused to contact placeholder recipient on %s (RULE-9)", msg.channel)
            raise UnsafeRecipient(f"placeholder recipient on a real channel: {msg.channel}")
        channel.send(msg)

    def notify_assignment(self, g) -> None:
        self.send(OutgoingMessage(channel="email", recipient_ref=f"officer:{g.officer_id}", template="assigned",
                                  body=f"Grievance {g.id} assigned to you, priority {g.priority}, due {ist(g.due_at):%Y-%m-%d}.",
                                  grievance_id=g.id, tier=g.priority.title() if g.priority else "Low"))
