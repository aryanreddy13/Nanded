from datetime import date
from pathlib import Path

import numpy as np
import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.core.models.case_memory import CaseMemory
from app.core.models.embeddings import HashEmbedder
from app.db.models import HistoricalCase
from app.db.seed import seed_domain
from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture(scope="module")
def cases():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, load_domain("district", ROOT))
        return list(s.exec(select(HistoricalCase)))


@pytest.fixture(scope="module")
def memory(cases):
    return CaseMemory.build(cases, HashEmbedder())


def test_hash_embedder_normalised_and_deterministic():
    e = HashEmbedder()
    a = e.embed(["water pipeline leaking"], "query")
    b = e.embed(["water pipeline leaking"], "passage")
    assert a.shape == (1, e.dim) and np.allclose(np.linalg.norm(a, axis=1), 1.0)
    assert np.allclose(a, b)


def test_similar_returns_k5_sorted(memory):
    hits = memory.similar("pothole damaged road near bus stand", k=5)
    assert len(hits) == 5
    sims = [h.similarity for h in hits]
    assert sims == sorted(sims, reverse=True)
    assert hits[0].similarity > 0.2


def test_resolution_days_computed(cases, memory):
    resolved = next(c for c in cases if c.resolution_date and not c.sensitive)
    open_case = next(c for c in cases if c.resolution_date is None and not c.sensitive)
    by_id = {p.grievance_id: p for p in memory.similar(resolved.complaint_text, k=50)}
    assert by_id[resolved.grievance_id].resolution_days == (resolved.resolution_date - resolved.submission_date).days
    hits = {p.grievance_id: p for p in memory.similar(open_case.complaint_text, k=50)}
    assert hits[open_case.grievance_id].resolution_days is None


def test_sensitive_text_not_returned(cases, memory):
    sens = next(c for c in cases if c.sensitive)
    hits = memory.similar(sens.complaint_text, k=20)
    sens_hits = [h for h in hits if h.sensitive]
    assert sens_hits, "sensitive precedents still count as evidence"
    assert all(h.complaint_text is None for h in sens_hits)
    assert all(h.complaint_text for h in hits if not h.sensitive)


def test_save_load_roundtrip(tmp_path, memory):
    memory.save(tmp_path)
    loaded = CaseMemory.load(tmp_path, HashEmbedder())
    q = "streetlight not working at night"
    assert [h.grievance_id for h in loaded.similar(q)] == [h.grievance_id for h in memory.similar(q)]


def test_empty_memory_returns_nothing():
    assert CaseMemory.build([], HashEmbedder()).similar("anything") == []
