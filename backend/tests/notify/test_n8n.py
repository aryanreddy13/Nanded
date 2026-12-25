"""n8n test-webhook delivery. Local hosts and webhook-test paths only (RULE-9). The outbox row is always the record;
the dispatcher forwards rows after they are committed and marks the ones n8n accepted."""
import json
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from app.config import Settings
from app.db.models import Grievance, OutboxMessage
from app.main import create_app
from app.notify.channels import Notifier, OutgoingMessage, UnsafeRecipient
from app.notify.n8n import WORKFLOWS, N8nClient, OutboxDispatcher, workflow_for
from fastapi.testclient import TestClient

BASE = "http://localhost:5678/webhook-test"


@pytest.fixture
def engine():
    e = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(e)
    return e


def queue(engine, **kw):
    msg = dict(channel="whatsapp", recipient_ref="officer:D001-O1", template="reminder",
               body="NS-000001 is due tomorrow; call 9876543210", grievance_id="NS-000001", tier="High") | kw
    with Session(engine) as s:
        Notifier.mock(s).send(OutgoingMessage(**msg))
        s.commit()


def dispatcher(engine, handler):
    return OutboxDispatcher(engine, N8nClient(BASE, transport=httpx.MockTransport(handler)))


def rows(engine):
    with Session(engine) as s:
        return list(s.exec(select(OutboxMessage).order_by(OutboxMessage.id)))


def recorder(seen, status=200):
    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(status, json={"delivered": "mock"})
    return handler


def test_posts_redacted_payload_to_tier_workflow_once(engine):
    seen = []
    d = dispatcher(engine, recorder(seen))
    queue(engine)
    d.dispatch_once()
    d.dispatch_once()
    assert len(seen) == 1
    url, body = seen[0]
    assert url == f"{BASE}/high_whatsapp"
    assert "9876543210" not in json.dumps(body) and body["tier"] == "High" and body["grievance_id"] == "NS-000001"
    assert [r.delivered for r in rows(engine)] == [True]


@pytest.mark.parametrize("handler", [lambda r: httpx.Response(404), lambda r: (_ for _ in ()).throw(httpx.ConnectError("down"))])
def test_failure_keeps_the_mock_record_and_is_not_retried(engine, handler):
    calls = []
    d = dispatcher(engine, lambda r: calls.append(1) or handler(r))
    queue(engine)
    d.dispatch_once()
    d.dispatch_once()
    assert len(calls) == 1 and [r.delivered for r in rows(engine)] == [False]


def test_messages_from_before_startup_are_not_flooded_out(engine):
    queue(engine)
    seen = []
    dispatcher(engine, recorder(seen)).dispatch_once()
    assert not seen


def test_placeholder_recipient_never_sent(engine):
    seen = []
    d = dispatcher(engine, recorder(seen))
    queue(engine, recipient_ref="MOCK-WEBHOOK-D001")
    queue(engine, recipient_ref="officer@dept.invalid")
    d.dispatch_once()
    assert not seen and [r.delivered for r in rows(engine)] == [False, False]


def test_confidential_case_text_stays_in_the_system(engine):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    with Session(engine) as s:
        s.add(Grievance(id="NS-000001", domain="district", taluka="Loha", description="x", description_redacted="x", language="en",
                        priority="HIGH", status="IN_PROGRESS", sensitive=True, submitted_at=now, due_at=now))
        s.commit()
    seen = []
    d = dispatcher(engine, recorder(seen))
    queue(engine, body="Meet the complainant at the hostel")
    d.dispatch_once()
    assert "hostel" not in json.dumps(seen) and seen[0][1]["grievance_id"] == "NS-000001"


def test_n8n_refuses_foreign_host():
    for base in ("https://hooks.example.com/webhook-test", "http://localhost:5678/webhook",
                 "http://10.0.0.5:5678/webhook-test"):
        with pytest.raises(UnsafeRecipient):
            N8nClient(base)
    N8nClient("http://n8n:5678/webhook-test")  # the compose service name is allowed


def test_workflow_per_tier():
    assert [workflow_for(t) for t in ("Critical", "High", "Medium", "Low", "?")] == \
        ["critical_ivr", "high_whatsapp", "medium_whatsapp", "low_digest", "low_digest"]


@pytest.mark.parametrize("enabled", [True, False])
def test_app_runs_the_dispatcher_only_when_enabled(tmp_path, enabled):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'n.db'}", hmac_secret="t", n8n_enabled=enabled,
                              n8n_webhook_base="http://127.0.0.1:9/webhook-test"), seed=True)
    with TestClient(app):
        assert (app.state.n8n is not None) is enabled


def test_workflow_files_listen_at_the_address_the_app_calls():
    """n8n serves `/webhook-test/<path>` only when the Webhook node has a `webhookId`; without one the address becomes
    `<workflow id>/<node name>/<path>` and every notification gets a 404."""
    folder = Path(__file__).resolve().parents[3] / "n8n" / "workflows"
    hooks = {f.stem: [n for n in json.loads(f.read_text(encoding="utf-8"))["nodes"]
                      if n["type"] == "n8n-nodes-base.webhook"] for f in folder.glob("*.json")}
    assert set(WORKFLOWS.values()) <= set(hooks)
    ids = []
    for name, nodes in hooks.items():
        assert [n["parameters"]["path"] for n in nodes] == [name]
        assert nodes[0].get("webhookId"), f"{name}: Webhook node has no webhookId"
        ids.append(nodes[0]["webhookId"])
    assert len(set(ids)) == len(ids)
