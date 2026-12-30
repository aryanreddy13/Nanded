"""A portal with a scripted model, and complaints as citizens file them."""
import json
from pathlib import Path

from sqlmodel import Session, select

from app.config import Settings
from app.db.models import LedgerEntry, OutboxMessage, ReviewItem
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app
from tests.auth import ANON

PHONE = "9876543210"


def reads(category_id=None, confidence=0.9, text="Potholes near Loha bus stand", others=(), taluka="Loha", locality="Loha Town"):
    """What the model makes of the citizen's words."""
    return lambda system, user: IntakeDraftLLM(category_id=category_id, other_category_ids=list(others), description=text, taluka=taluka, locality=locality, urgency="medium",
                                               language="en", confidence=confidence, summary_en="a problem", sentiment="calm", english_text=text)


def audits(category_id="C001", department_id="D001", confidence=0.95):
    return lambda system, user: AuditLLM(category_id=category_id, department_id=department_id, priority="HIGH", sensitive=False, confidence=confidence, reasoning_summary="checked")


def portal(tmp_path: Path, intake, audit=None, domain="district"):
    return create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'h.db').as_posix()}", hmac_secret="t", llm_provider="fake", domain=domain), seed=True,
                      llm=FakeLLM({IntakeDraftLLM: intake, **({AuditLLM: audit} if audit else {})}))


def file(c, text="Potholes near Loha bus stand", phone=PHONE, **more) -> str:
    d = c.post("/api/intake/draft", json={"session_id": f"s-{phone}", "text": text}, headers=ANON).json()
    for _ in range(4):  # the assistant asks once or twice before it lets an unclear complaint pass
        if d["ready_to_confirm"] or d["allow_unverified_location"]:
            break
        d = c.post("/api/intake/draft", json={"session_id": f"s-{phone}", "draft_id": d["draft_id"], "text": "I do not know"}, headers=ANON).json()
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": phone, "allow_unverified_location": True, **more}, headers=ANON)
    assert r.status_code == 201, r.text
    return r.json()["grievance_id"]


def ledger(app, gid, tool=None) -> list[dict]:
    with Session(app.state.engine) as s:
        rows = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq))]
    return [r for r in rows if r.get("record_id") == gid and tool in (None, r["tool"])]


def mails(app, gid, template) -> list[str]:
    with Session(app.state.engine) as s:
        return [f"{m.recipient_ref}|{m.body_redacted}" for m in s.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.template == template).order_by(OutboxMessage.id))]


def items(app, gid) -> list[tuple[str, str]]:
    with Session(app.state.engine) as s:
        return [(i.kind, i.state) for i in s.exec(select(ReviewItem).where(ReviewItem.grievance_id == gid, ReviewItem.kind != "dup").order_by(ReviewItem.id))]
