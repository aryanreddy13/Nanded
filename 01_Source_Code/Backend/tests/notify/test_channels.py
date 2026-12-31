import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.db.models import OutboxMessage
from app.notify.channels import MockChannel, Notifier, OutgoingMessage, UnsafeRecipient


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def msg(recipient="officer:SUPERVISOR", channel="email", body="Call 9876543210 about NS-000001"):
    return OutgoingMessage(channel=channel, recipient_ref=recipient, template="assigned", body=body,
                           grievance_id="NS-000001", tier="Medium")


def test_mock_channel_writes_redacted_outbox(session):
    MockChannel(session).send(msg())
    session.commit()
    row = session.exec(select(OutboxMessage)).one()
    assert "9876543210" not in row.body_redacted and "[PHONE]" in row.body_redacted
    assert row.channel == "email" and row.recipient_ref == "officer:SUPERVISOR" and not row.delivered


class RecordingChannel:
    name = "real_sms"
    mock = False

    def __init__(self):
        self.sent = []

    def send(self, m):
        self.sent.append(m)


@pytest.mark.parametrize("recipient", ["pwd.nanded@example.invalid", "MOCK-WEBHOOK-D001"])
def test_placeholder_recipient_never_dialled(session, recipient):
    real = RecordingChannel()
    n = Notifier(session, channels={"email": real})
    with pytest.raises(UnsafeRecipient):
        n.send(msg(recipient=recipient))
    assert real.sent == []


def test_placeholder_recipient_ok_on_mock(session):
    n = Notifier.mock(session)
    n.send(msg(recipient="MOCK-WEBHOOK-D001"))
    session.commit()
    assert session.exec(select(OutboxMessage)).one().recipient_ref == "MOCK-WEBHOOK-D001"


def test_unknown_channel_rejected(session):
    with pytest.raises(ValueError):
        OutgoingMessage(channel="pager", recipient_ref="x", template="t", body="b", grievance_id="g", tier="Low")
