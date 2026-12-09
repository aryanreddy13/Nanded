"""Embed the history once and cache it where the app loads it (data/indexes/<domain>/<embedder>-<fingerprint>).

Usage: python scripts/build_index.py --domain district [--embedder gemini|hash|<st-model>]
Gemini calls are batched (100/request) with exponential backoff on 429.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.models import case_memory_store  # noqa: E402
from app.db.seed import needs_reseed, seed_domain  # noqa: E402
from app.db.session import get_engine, init_db  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--domain", default="district")
ap.add_argument("--embedder", default=None, help="default: EMBEDDER setting")
args = ap.parse_args()
settings = get_settings()
if args.embedder:
    settings = settings.model_copy(update={"embedder": args.embedder})
engine = get_engine(settings)
init_db(engine)
domain = load_domain(args.domain, ROOT)
with Session(engine) as s:
    if needs_reseed(s, domain):
        seed_domain(s, domain)
name, _ = case_memory_store._embedder(settings)
if name != settings.embedder:
    sys.exit(f"embedder {settings.embedder!r} unavailable (missing key or package); refusing to cache a fallback index")
t0 = time.time()
memory = case_memory_store.load_or_build(domain, settings, engine, allow_remote_build=True)
print(f"{len(memory)} history cases indexed with {name} in {time.time() - t0:.1f}s (cached under data/indexes/{domain.name}/)")
