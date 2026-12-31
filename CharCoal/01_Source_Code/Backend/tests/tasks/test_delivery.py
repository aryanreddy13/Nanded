"""What only shows with more than one server or connection: each message is sent once, and waiting for a lock stays patient."""
import threading
import time
from datetime import timedelta

from sqlmodel import Session, select

from app.db.models import Alert, OutboxMessage, utcnow
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.graph import NotifyDispatcher
from tests.rules.helpers import rows
from tests.tasks.helpers import GID, LIGHT, SENIOR, burst, mails, move, ok, plan


class Slow:
    """A mail server that needs a moment, long enough for the other dispatcher to look at the same message."""
    mock = True

    def __init__(self):
        self.sent, self.busy, self.go = [], threading.Event(), threading.Event()

    def deliver(self, payload):
        self.busy.set()
        self.go.wait(3)
        self.sent.append(payload["id"])


def loop(app, c):
    app.state.notify_dispatcher.stop()
    burst(app)
    ok(plan(c))
    move(c, LIGHT, "D008"), move(c, LIGHT, "D005")
    (m,) = mails(app, "task_loop")
    assert m.recipient_ref == f"officer:{SENIOR}"
    return m


def test_two_servers_send_the_senior_officer_one_message(live):
    c, app = live
    m = loop(app, c)
    if m.delivered:  # the running server was faster
        with Session(app.state.engine) as s:
            row = s.get(OutboxMessage, m.id)
            row.delivered, row.attempts, row.claimed_at = False, None, None
            s.add(row), s.commit()
    mail = Slow()
    one, two = (NotifyDispatcher(app.state.engine, channels={"email": mail}) for _ in range(2))  # a lock each, as two processes have
    first = threading.Thread(target=one.dispatch_once, args=(GID,))
    first.start()
    assert mail.busy.wait(10)
    second = threading.Thread(target=two.dispatch_once, args=(GID,))
    second.start()
    second.join(1.0)
    mail.go.set()
    first.join(20), second.join(20)
    assert len(mail.sent) == len(set(mail.sent)) and mail.sent.count(m.id) == 1
    assert all(x.delivered for x in rows(app, OutboxMessage, grievance_id=GID))


def test_a_message_whose_server_died_while_sending_is_sent_later(live):
    c, app = live
    m = loop(app, c)

    def claimed(ago):
        with Session(app.state.engine) as s:
            row = s.get(OutboxMessage, m.id)
            row.delivered, row.attempts, row.claimed_at = False, None, utcnow() - ago
            s.add(row), s.commit()
        mail = Slow()
        mail.go.set()
        NotifyDispatcher(app.state.engine, channels={"email": mail}).dispatch_once(GID)
        return mail.sent.count(m.id)
    assert claimed(timedelta(seconds=20)) == 0 and claimed(timedelta(minutes=6)) == 1


def test_every_connection_keeps_waiting_ten_seconds_for_a_lock(live):
    """A change waits only briefly for the database while it holds the audit lock; afterwards its connection is as before."""
    c, app = live
    engine = app.state.engine
    held = [engine.connect() for _ in range(3)]  # several connections in the pool
    [x.close() for x in held]
    for _ in range(4):
        with Session(engine) as s:
            chain.in_one(s, lambda record: None)
    held = [engine.connect() for _ in range(4)]
    seen = [x.exec_driver_sql("PRAGMA busy_timeout").scalar() for x in held]
    [x.close() for x in held]
    assert seen == [10000] * 4


def test_two_actions_with_audit_entries_do_not_block_each_other(live):
    """One has written and is about to log it; meanwhile the other logs something. Neither may wait for what the other holds."""
    c, app = live
    app.state.notify_dispatcher.stop()
    written, failed = threading.Event(), []

    def note(session, what):
        chain.append(session, HumanRecord(actor="HUMAN", user_id="SUPERVISOR", timestamp=utcnow(), tool="test", record_id="X", decision=what))

    def first():
        with Session(app.state.engine) as s:
            s.add(Alert(kind="test", message="written first"))
            s.flush()
            written.set()
            time.sleep(0.5)
            note(s, "FIRST")

    def second():
        written.wait(5)
        with Session(app.state.engine) as s:
            note(s, "SECOND")

    def run(f):
        try:
            f()
        except Exception as e:
            failed.append(repr(e)[:200])
    start = time.monotonic()
    ts = [threading.Thread(target=run, args=(f,)) for f in (first, second)]
    [t.start() for t in ts], [t.join(40) for t in ts]
    assert not failed and time.monotonic() - start < 5
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok and s.exec(select(Alert).where(Alert.kind == "test")).one()


def test_many_changes_at_once_survive_connections_beyond_the_pool(live):
    c, app = live
    failed = []

    def change():
        try:
            with Session(app.state.engine) as s:
                chain.in_one(s, lambda record: (record(HumanRecord(actor="HUMAN", user_id="x", timestamp=utcnow(), tool="t", record_id="Y", decision="MANY")), time.sleep(0.02)))
        except Exception as e:
            failed.append(repr(e)[:200])
    ts = [threading.Thread(target=change) for _ in range(14)]
    [t.start() for t in ts], [t.join(60) for t in ts]
    assert not failed
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
