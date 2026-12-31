"""Tests for Why card (hides sensitive precedents) and officer copilot (never auto-sends)."""
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus, OutboxMessage
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import ReplyDraftLLM
from app.main import create_app
from tests.auth import staff_client


def test_why_card_hides_sensitive_precedents(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'why.db'}", hmac_secret="test-why", llm_provider="fake"),
        seed=True,
        llm=FakeLLM({}),
    )
    now = datetime.now(timezone.utc)
    with staff_client(app) as c:
        with Session(app.state.engine) as s:
            s.add(Grievance(
                id="NS-800001", domain="district", category_id="C001", department_id="D001",
                description="raw", description_redacted="Potholes near Loha bus stand",
                english_text="Potholes near Loha bus stand", language="mr",
                taluka="Loha", priority="HIGH", status=GrievanceStatus.ASSIGNED, sensitive=False,
                submitted_at=now, due_at=now,
            ))
            s.add(Grievance(
                id="NS-800002", domain="district", category_id="C017", department_id="D017",
                description="raw sens", description_redacted="Women safety issue",
                english_text="Women safety issue", language="en",
                taluka="Nanded", priority="CRITICAL", status=GrievanceStatus.HUMAN_REVIEW, sensitive=True,
                submitted_at=now, due_at=now,
            ))
            s.commit()

        r1 = c.get("/api/grievances/NS-800001/why")
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["label"] == "recommendation"
        assert b1["routed_because"]
        assert len(b1["top_precedents"]) <= 3
        sens_ids = {cat["category_id"] for cat in c.get("/api/categories").json() if cat["sensitive"]}
        assert all(p.get("category_id") not in sens_ids for p in b1["top_precedents"])

        r2 = c.get("/api/grievances/NS-800002/why")
        assert r2.status_code == 200
        assert r2.json()["top_precedents"] == []


def test_copilot_does_not_send_and_falls_back_on_llm_error(tmp_path):
    llm = FakeLLM({
        ReplyDraftLLM: [ReplyDraftLLM(text="तुमच्या तक्रारीवर काम सुरू आहे.", language="mr")],
    })
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'cop.db'}", hmac_secret="test-cop", llm_provider="fake"),
        seed=True,
        llm=llm,
    )
    now = datetime.now(timezone.utc)
    with staff_client(app) as c:
        with Session(app.state.engine) as s:
            s.add(Grievance(
                id="NS-800003", domain="district", category_id="C001", department_id="D001",
                description="My name is Ravi 9876543210 potholes", description_redacted="My name is [PERSON_1] [PHONE] potholes",
                language="mr", taluka="Loha", priority="HIGH", status=GrievanceStatus.ASSIGNED,
                submitted_at=now, due_at=now,
            ))
            s.commit()

        r = c.post("/api/grievances/NS-800003/copilot-reply")
        assert r.status_code == 200
        body = r.json()
        assert body["sent"] is False
        assert body["label"] == "recommendation"
        assert body["language"] == "mr"
        assert "9876543210" not in llm.calls[-1]["user"]

        with Session(app.state.engine) as s:
            assert s.exec(select(OutboxMessage)).all() == []  # never auto-sends

        # LLM failure -> template fallback, still 200, sent=False
        app.state.llm = FakeLLM({}, raise_error=LLMError("down"))
        r_fail = c.post("/api/grievances/NS-800003/copilot-reply")
        assert r_fail.status_code == 200
        assert r_fail.json()["sent"] is False
        assert r_fail.json()["draft_text"]


def test_why_card_speaks_the_citizens_language(tmp_path):
    from types import SimpleNamespace

    from app.config import REPO_ROOT
    from app.domain.loader import load_domain
    from app.insights.why import why_card

    domain = load_domain("district", REPO_ROOT)
    now = datetime.now(timezone.utc)
    for cat, sensitive in (("C001", False), ("C017", True), (None, False)):
        g = SimpleNamespace(id="NS-1", department_id=None, category_id=cat, sensitive=sensitive, taluka="Loha",
                            language="en", eta_low=None, eta_high=None, submitted_at=now, due_at=now)
        texts = {lang: why_card(g, domain, lang=lang)["routed_because"] for lang in ("en", "hi", "mr")}
        assert len(set(texts.values())) == 3
        assert not any("\u0900" <= ch <= "\u097f" for ch in texts["en"])
        assert all(any("\u0900" <= ch <= "\u097f" for ch in texts[k]) for k in ("hi", "mr"))
