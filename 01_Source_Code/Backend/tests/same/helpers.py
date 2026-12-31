"""Citizens who report the same problem, on a portal with a scripted model."""
import json

from sqlmodel import Session, select

from app.db.models import Alert, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage
from app.core import verification
from app.core.closure_flow import provisionally_close
from tests.auth import ANON, auth
from tests.handover.helpers import audits, portal, reads

FIRST = "9876500000"
LAT, LON = 18.9560, 77.1190  # near Loha


def phone(n: int) -> str:
    return f"98765{n:05d}"


def draft(c, session="s", text="Potholes on the main road of Loha", **more):
    r = c.post("/api/intake/draft", json={"session_id": session, "text": text, **more}, headers=ANON)
    assert r.status_code == 200, r.text
    return r.json()


def send(c, tel=FIRST, text="Potholes on the main road of Loha", spot=None, **more):
    """Draft and submit at once, as somebody who was not asked anything."""
    d = draft(c, f"s-{tel}", text, **({"lat": spot[0], "lon": spot[1]} if spot else {}))
    return c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": tel, **more}, headers=ANON)


def same(c, tel, text="Potholes on the main road of Loha", spot=None):
    d = draft(c, f"s-{tel}", text, **({"lat": spot[0], "lon": spot[1]} if spot else {}))
    r = c.post("/api/intake/same", json={"session_id": f"s-{tel}", "draft_id": d["draft_id"], "phone": tel, "language": "en"}, headers=ANON)
    assert r.status_code == 200, r.text
    return d, r.json()["match"]


def join(c, gid, tel, **more):
    return c.post(f"/api/grievances/{gid}/join", json={"phone": tel, "language": "en", **more}, headers=ANON)


def post(c, gid, what, **body):
    return c.post(f"/api/grievances/{gid}/{what}", json=body, headers=ANON)


def public(c, gid):
    return c.get(f"/api/grievances/{gid}", headers=ANON).json()


def row(c, gid, who=None):
    return next(r for r in c.get("/api/grievances", headers=auth(who) if who else None).json() if r["grievance_id"] == gid)


def case(app, gid) -> Grievance:
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def count(app) -> int:
    with Session(app.state.engine) as s:
        return len(s.exec(select(Grievance.id)).all())


def alerts(app, kind) -> list[Alert]:
    with Session(app.state.engine) as s:
        return list(s.exec(select(Alert).where(Alert.kind == kind)))


def mails(app, template) -> list[OutboxMessage]:
    with Session(app.state.engine) as s:
        return list(s.exec(select(OutboxMessage).where(OutboxMessage.template == template)))


def ledger(app, decision) -> list[dict]:
    with Session(app.state.engine) as s:
        return [r for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq)) if (r := json.loads(e.record_json))["decision"] == decision]


def reported_done(app, gid):
    """The department says the work is done; from now on the citizen can answer."""
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.status = GrievanceStatus.IN_PROGRESS
        provisionally_close(s, g, app.state.domain, "HUMAN", g.officer_id, "repaired")
        s.commit()
