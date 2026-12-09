"""Tests for networkx Grievance Graph, root-cause ranking, and permanent-fix brief."""
from datetime import datetime, timezone

from sqlmodel import Session

from app.config import REPO_ROOT, Settings
from app.core.fcaw.profiles import load_profiles
from app.core.graph.brief import permanent_fix_brief
from app.core.graph.grievance_graph import build_graph, root_causes
from app.db.models import Grievance, GrievanceStatus
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import ReplyDraftLLM


def test_distinct_citizens_and_recurrence_and_brief(tmp_path):
    domain = load_domain("district", REPO_ROOT)
    profiles, tiers = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
    engine = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'gg.db'}", hmac_secret="t"))
    init_db(engine)
    now = datetime.now(timezone.utc)

    with Session(engine) as s:
        # 2 complaints from SAME citizen at Loha road, 2 from distinct citizens at Nanded transformer
        for gid, hmac, tal, desc, st in [
            ("NS-1", "h1", "Loha", "potholes on road", GrievanceStatus.ASSIGNED),
            ("NS-2", "h1", "Loha", "potholes on road again", GrievanceStatus.ASSIGNED),
            ("NS-3", "h2", "Nanded", "transformer spark", GrievanceStatus.REOPENED),
            ("NS-4", "h3", "Nanded", "transformer outage", GrievanceStatus.REOPENED),
        ]:
            s.add(Grievance(
                id=gid, domain="district", category_id="C001", department_id="D001",
                description=desc, description_redacted=desc, language="en", taluka=tal,
                priority="HIGH", status=st, citizen_hmac=hmac, submitted_at=now, due_at=now,
            ))
        s.commit()

        G = build_graph(s, domain)
        rcs = root_causes(G, profiles, tiers)
        assert len(rcs) >= 2
        nanded_tx = next(r for r in rcs if "transformer" in r["asset_or_location"])
        loha_rd = next(r for r in rcs if "road" in r["asset_or_location"])
        assert nanded_tx["distinct_citizens"] == 2
        assert loha_rd["distinct_citizens"] == 1
        assert nanded_tx["recurrence"] >= 2
        assert nanded_tx["fcaw"]["label"] == "recommendation"

        # Brief with LLM
        b1 = permanent_fix_brief(nanded_tx, FakeLLM({ReplyDraftLLM: [ReplyDraftLLM(text="Fix NS-3, NS-4.", language="en")]}))
        assert "NS-3" in b1 and "NS-4" in b1

        # Brief template fallback on LLMError
        b2 = permanent_fix_brief(nanded_tx, FakeLLM({}, raise_error=LLMError("down")))
        assert "NS-3" in b2 and "NS-4" in b2
