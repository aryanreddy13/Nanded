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


def _named(memory: CaseMemory, name: str) -> CaseMemory:
    memory.embedder_name = name
    return memory


LOCAL_EMBEDDERS = {"hash", "bm25"}


def _cache_dir(domain, settings, name):
    key = f"{re.sub(r'[^a-z0-9]+', '-', name.lower())}-{history_fingerprint(domain)[:12]}"
    return settings.repo_root / "data" / "indexes" / domain.name / key


def load_or_build(domain, settings, engine, allow_remote_build: bool = False) -> CaseMemory:
    """Cache key = embedder + history CSV fingerprint, so any fresh database seeded from the same CSV
    reuses it. A remote (API) embedder's history index is built only by scripts/build_index.py
    (allow_remote_build=True); server startup just loads it, and without it serves the offline index."""
    name, embedder = _embedder(settings)
    directory = _cache_dir(domain, settings, name)
    if (directory / "vectors.npy").exists():
        return _named(CaseMemory.load(directory, embedder), name)
    if name not in LOCAL_EMBEDDERS and not allow_remote_build:
        log.warning("no cached %s index for %s history; run scripts/build_index.py --domain %s before starting "
                    "the server. Using the offline hash index meanwhile.", name, domain.name, domain.name)
        name, embedder = "hash", HashEmbedder()
        directory = _cache_dir(domain, settings, name)
        if (directory / "vectors.npy").exists():
            return _named(CaseMemory.load(directory, embedder), name)
    with Session(engine) as s:
        memory = CaseMemory.build(list(s.exec(select(HistoricalCase))), embedder)
    if len(memory):  # never cache an empty index: it would shadow the real history under the same key
        memory.save(directory)
    return _named(memory, name)
