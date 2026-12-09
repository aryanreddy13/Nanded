import numpy as np
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT, Settings
from app.core.models import case_memory_store
from app.core.models.embeddings import HashEmbedder
from app.db.seed import seed_domain
from app.domain.loader import load_domain


class Counting(HashEmbedder):
    def __init__(self):
        super().__init__()
        self.passages = 0

    def embed(self, texts, kind):
        if kind == "passage":
            self.passages += len(texts)
        return super().embed(texts, kind)


def test_history_indexed_once_then_loaded_from_disk(tmp_path, monkeypatch):
    domain = load_domain("district", REPO_ROOT)
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, domain)
    counter = Counting()
    monkeypatch.setattr(case_memory_store, "_embedder", lambda settings: ("gemini", counter))
    settings = Settings(hmac_secret="t", repo_root=tmp_path, embedder="gemini")
    first = case_memory_store.load_or_build(domain, settings, engine)
    assert counter.passages == len(first) > 0
    second = case_memory_store.load_or_build(domain, settings, engine)
    assert counter.passages == len(first)  # no re-embedding: vectors cached on disk
    assert [h.grievance_id for h in second.similar("pothole")] == [h.grievance_id for h in first.similar("pothole")]


def test_query_embedding_failure_returns_no_precedents():
    from app.core.models.case_memory import CaseMemory

    class Flaky(HashEmbedder):
        def embed(self, texts, kind):
            if kind == "query":
                raise RuntimeError("network down")
            return super().embed(texts, kind)

    mem = CaseMemory(np.eye(3, 256, dtype=np.float32), [{"grievance_id": "G", "category_id": "C", "department_id": "D",
                     "resolution_days": 1, "outcome": "Closed", "citizen_feedback": "", "sla_days": 1,
                     "sensitive": False, "text": "x"}] * 3, Flaky())
    assert mem.similar("anything") == []


def test_fresh_database_startup_indexes_seeded_history(tmp_path):
    from fastapi.testclient import TestClient

    from app.llm.fake import FakeLLM
    from app.main import create_app

    settings = Settings(hmac_secret="t", database_url=f"sqlite:///{tmp_path / 'fresh.db'}", repo_root=REPO_ROOT,
                        embedder="hash", llm_provider="fake")
    app = create_app(settings, llm=FakeLLM({}))
    with TestClient(app):
        assert len(app.state.case_memory) > 0


def test_empty_index_never_cached(tmp_path):
    domain = load_domain("district", REPO_ROOT)
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)  # no history seeded
    settings = Settings(hmac_secret="t", repo_root=tmp_path, embedder="hash")
    assert len(case_memory_store.load_or_build(domain, settings, engine)) == 0
    assert not list((tmp_path / "data" / "indexes").rglob("vectors.npy"))
