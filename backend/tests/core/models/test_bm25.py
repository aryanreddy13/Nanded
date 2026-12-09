import numpy as np

from app.core.models.case_memory import CaseMemory
from app.core.models.embeddings import BM25Embedder, get_embedder

HISTORY = [
    "Large potholes on the main road near the bus stand cause accidents",
    "Water supply has stopped in our ward for five days",
    "Street light not working near the school for two weeks",
    "Garbage not collected from the market area, bad smell",
    "Road surface broken with deep potholes after rain",
]


def fitted():
    e = BM25Embedder()
    e.embed(HISTORY, "passage")
    return e


def test_paraphrase_ranks_matching_case_first():
    e = fitted()
    q = e.embed(["Big pothole on the road near the bus stand, vehicles slip"], "query")[0]
    sims = e.embed(HISTORY, "passage") @ q
    assert int(np.argmax(sims)) == 0 and sims[0] > 0.35
    assert sims[1] < 0.1  # water supply: unrelated


def test_unknown_language_gives_zero_vector_not_crash():
    e = fitted()
    q = e.embed(["रस्त्यावर खड्डे"], "query")
    assert q.shape == (1, e.dim) and float(np.abs(q).sum()) == 0.0


def test_vectors_are_unit_length_and_deterministic():
    a, b = fitted(), fitted()
    v = a.embed(["water supply stopped"], "query")
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0)
    assert np.allclose(v, b.embed(["water supply stopped"], "query"))


def test_stopwords_and_plurals_do_not_dominate():
    e = fitted()
    q = e.embed(["the potholes"], "query")[0]
    p = e.embed(["the pothole"], "query")[0]
    assert float(q @ p) > 0.99


def test_state_round_trips_through_case_memory_cache(tmp_path):
    from datetime import date

    from app.db.models import HistoricalCase

    cases = [HistoricalCase(grievance_id=f"G{i}", complaint_text=t, category_id="C001", category="Roads",
                            subcategory="x", department_id="D001", broad_location_taluka="Loha",
                            broad_location_locality="x", submission_date=date(2026, 1, 1), status="Open",
                            priority="MEDIUM", sla_days=7, sensitive=False)
             for i, t in enumerate(HISTORY)]
    mem = CaseMemory.build(cases, BM25Embedder())
    mem.save(tmp_path)
    again = CaseMemory.load(tmp_path, BM25Embedder())  # fresh, unfitted embedder
    assert [h.grievance_id for h in again.similar("potholes near the bus stand", 2)] == \
        [h.grievance_id for h in mem.similar("potholes near the bus stand", 2)]


def test_get_embedder_bm25_and_default_setting():
    from app.config import Settings

    assert isinstance(get_embedder("bm25"), BM25Embedder)
    assert Settings.model_fields["embedder"].default == "bm25"
