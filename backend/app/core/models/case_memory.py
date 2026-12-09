"""Case Memory: top-k similar historical cases as evidence for routing (spec 5.3).

Evidence only; never overrides policy. Sensitive precedents count as evidence but their text is
never returned. Exact inner-product search in numpy (history is small); FAISS when installed.
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from app.core.models.embeddings import Embedder
from app.db.models import HistoricalCase


class Precedent(BaseModel):
    grievance_id: str
    category_id: str
    department_id: str
    similarity: float
    resolution_days: int | None
    outcome: str
    citizen_feedback: str
    sla_days: int
    sensitive: bool
    complaint_text: str | None  # None for sensitive cases


def _meta(c: HistoricalCase) -> dict:
    days = (c.resolution_date - c.submission_date).days if c.resolution_date else None
    return {
        "grievance_id": c.grievance_id, "category_id": c.category_id, "department_id": c.department_id,
        "resolution_days": days, "outcome": c.status, "citizen_feedback": c.citizen_feedback,
        "sla_days": c.sla_days, "sensitive": c.sensitive, "text": None if c.sensitive else c.complaint_text,
    }


class CaseMemory:
    def __init__(self, vectors: np.ndarray, meta: list[dict], embedder: Embedder):
        self._vectors = vectors.astype(np.float32)
        self._meta = meta
        self._embedder = embedder
        self._index = None
        try:  # optional acceleration
            import faiss  # type: ignore[import-not-found]

            if len(meta):
                self._index = faiss.IndexFlatIP(vectors.shape[1])
                self._index.add(self._vectors)
        except Exception:
            self._index = None

    @classmethod
    def build(cls, cases: list[HistoricalCase], embedder: Embedder) -> "CaseMemory":
        texts = [c.complaint_text for c in cases]
        vectors = embedder.embed(texts, "passage") if texts else np.zeros((0, embedder.dim), dtype=np.float32)
        return cls(vectors, [_meta(c) for c in cases], embedder)

    def save(self, directory: Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        np.save(directory / "vectors.npy", self._vectors)
        (directory / "meta.json").write_text(json.dumps(self._meta, ensure_ascii=False, default=str), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path, embedder: Embedder) -> "CaseMemory":
        directory = Path(directory)
        vectors = np.load(directory / "vectors.npy")
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        return cls(vectors, meta, embedder)

    def __len__(self) -> int:
        return len(self._meta)

    def similar(self, text: str, k: int = 5) -> list[Precedent]:
        if not self._meta:
            return []
        q = self._embedder.embed([text], "query")
        k = min(k, len(self._meta))
        if self._index is not None:
            scores, idx = self._index.search(q, k)
            pairs = list(zip(idx[0].tolist(), scores[0].tolist()))
        else:
            sims = self._vectors @ q[0]
            top = np.argsort(-sims, kind="stable")[:k]
            pairs = [(int(i), float(sims[i])) for i in top]
        out = []
        for i, score in pairs:
            m = self._meta[i]
            out.append(Precedent(
                grievance_id=m["grievance_id"], category_id=m["category_id"], department_id=m["department_id"],
                similarity=round(float(score), 4), resolution_days=m["resolution_days"], outcome=m["outcome"],
                citizen_feedback=m["citizen_feedback"], sla_days=m["sla_days"], sensitive=m["sensitive"],
                complaint_text=m["text"],
            ))
        return out
