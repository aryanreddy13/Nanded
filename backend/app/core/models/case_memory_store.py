"""Load the case-memory index for (domain, embedder, history fingerprint) or build and cache it."""
import logging
import re

from sqlmodel import Session, select

from app.core.models.case_memory import CaseMemory
from app.core.models.embeddings import HashEmbedder, get_embedder
from app.db.models import HistoricalCase
from app.db.seed import history_fingerprint

log = logging.getLogger(__name__)


def _embedder(settings):
    name = settings.embedder
    try:
        return name, get_embedder(name, api_key=settings.gemini_api_key, openai_api_key=settings.openai_api_key)
    except Exception as e:  # model or package missing: keep running on the offline embedder
        log.warning("embedder %s unavailable (%s); using hash embedder", name, type(e).__name__)
        return "hash", HashEmbedder()


def load_or_build(domain, settings, engine) -> CaseMemory:
    name, embedder = _embedder(settings)
    key = f"{re.sub(r'[^a-z0-9]+', '-', name.lower())}-{history_fingerprint(domain)[:12]}"
    directory = settings.repo_root / "data" / "indexes" / domain.name / key
    if (directory / "vectors.npy").exists():
        return CaseMemory.load(directory, embedder)
    with Session(engine) as s:
        memory = CaseMemory.build(list(s.exec(select(HistoricalCase))), embedder)
    if len(memory):  # never cache an empty index: it would shadow the real history under the same key
        memory.save(directory)
    return memory
