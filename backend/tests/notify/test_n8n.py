"""Task 2.6: n8n test-webhook channel. Local hosts and webhook-test paths only (RULE-9); failures fall back to mock."""
import json

import httpx
import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.db.models import OutboxMessage
from app.notify.channels import Notifier, OutgoingMessage, UnsafeRecipient
from app.notify.n8n import N8nChannel, workflow_for


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


MSG = OutgoingMessage(channel="whatsapp", recipient_ref="officer:D001-O1", template="reminder",
                      body="NS-000001 is due tomorrow; call 9876543210", grievance_id="NS-000001", tier="High")


def test_posts_redacted_payload_to_tier_workflow(session):
    seen = []

    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"delivered": "mock"})
    ch = N8nChannel("http://localhost:5678/webhook-test", session, transport=httpx.MockTransport(handler))
    ch.send(MSG)
    url, body = seen[0]
    assert url == "http://localhost:5678/webhook-test/high_whatsapp"
    assert "9876543210" not in json.dumps(body) and body["tier"] == "High" and body["grievance_id"] == "NS-000001"
    row = session.exec(select(OutboxMessage)).one()
    assert row.delivered and row.channel == "whatsapp"


def test_n8n_failure_falls_back_to_mock(session):
    ch = N8nChannel("http://localhost:5678/webhook-test", session,
                    transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    ch.send(MSG)
    row = session.exec(select(OutboxMessage)).one()
    assert row.delivered is False and "9876543210" not in row.body_redacted


def test_n8n_refuses_foreign_host(session):
    for base in ("https://hooks.example.com/webhook-test", "http://localhost:5678/webhook",
                 "http://10.0.0.5:5678/webhook-test"):
        with pytest.raises(UnsafeRecipient):
            N8nChannel(base, session)
    N8nChannel("http://n8n:5678/webhook-test", session)  # the compose service name is allowed


def test_workflow_per_tier():
    assert [workflow_for(t) for t in ("Critical", "High", "Medium", "Low", "?")] == \
        ["critical_ivr", "high_whatsapp", "medium_whatsapp", "low_digest", "low_digest"]


def test_placeholder_recipient_never_sent_via_n8n(session):
    calls = []
    ch = N8nChannel("http://localhost:5678/webhook-test", session,
                    transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200)))
    notifier = Notifier(session, {"whatsapp": ch})
    with pytest.raises(UnsafeRecipient):
        notifier.send(MSG.model_copy(update={"recipient_ref": "MOCK-WEBHOOK-D001"}))
    assert not calls
