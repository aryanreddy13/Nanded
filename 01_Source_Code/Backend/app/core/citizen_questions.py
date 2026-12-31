"""A person asks the citizen for something that is missing. The question stands on the tracking page; the answer is only
for the department and the supervisor. Both are redacted."""
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.core import first_response
from app.core.closure_flow import notify_citizen
from app.core.handover import HandoverError, _change
from app.db.models import CitizenQuestion, Grievance, GrievanceStatus, StatusEvent
from app.domain.models import DomainConfig, Officer
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.privacy.redact import redact

OVER = (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED)


def _human(record, gid: str, user: str, tool: str, decision: str) -> None:  # that something was asked, not the words
    record(HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool, record_id=gid, decision=decision, note="text kept with the case"))


def ask(session: Session, gid: str, me: Officer, question: str, now: datetime) -> int:
    question = redact(question.strip()).text

    def work(g: Grievance, record) -> int:
        if me.level < 2 and g.officer_id != me.officer_id:
            raise HandoverError(403, "only the supervisor or the department that has the case asks the citizen")
        if g.status in OVER:
            raise HandoverError(409, f"this case is {g.status}")
        q = CitizenQuestion(grievance_id=gid, question=question, asked_by=me.officer_id, asked_at=now)
        session.add_all([q, StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=me.officer_id, note="the citizen was asked for more information", at=now)])
        session.flush()
        notify_citizen(session, g, "citizen_question")
        first_response.by_a_person(session, gid, me.officer_id, "ask_citizen", question, now)
        _human(record, gid, me.officer_id, "ask_citizen", "CITIZEN_ASKED")
        return q.id

    return _change(session, gid, work)


def answer(session: Session, domain: DomainConfig, gid: str, qid: int, who: str, text: str, now: datetime) -> None:
    text = redact(text.strip()).text

    def work(g: Grievance, record) -> None:
        q = session.get(CitizenQuestion, qid, populate_existing=True)
        if q is None or q.grievance_id != gid:
            raise HandoverError(404, "there is no such question")
        if q.answered_at:
            raise HandoverError(409, "this question was answered already")
        if g.status in OVER:
            raise HandoverError(409, f"this case is {g.status}")
        q.answer, q.answered_at = text, now
        session.add_all([q, StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="CITIZEN", user_id=who, note="the citizen answered a question", at=now)])
        Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{g.officer_id or domain.accounts.supervisor_id}", template="citizen_answered",
                                                    body=f"The citizen answered your question about {gid}.", grievance_id=gid, tier=(g.priority or "LOW").title()))
        _human(record, gid, who, "citizen", "CITIZEN_ANSWERED")

    _change(session, gid, work)


def view(session: Session, gid: str, answers: bool) -> list[dict]:
    """The tracking page is public: it shows the question, never the answer."""
    return [{"id": q.id, "question": q.question, "asked_at": q.asked_at, "answered": q.answered_at is not None, **({"answer": q.answer, "answered_at": q.answered_at} if answers else {})}
            for q in session.exec(select(CitizenQuestion).where(CitizenQuestion.grievance_id == gid).order_by(CitizenQuestion.id))]
