"""Build the case-memory index for a domain. Usage: python scripts/build_index.py --domain district [--embedder hash]"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.models.case_memory import CaseMemory  # noqa: E402
from app.core.models.embeddings import get_embedder  # noqa: E402
from app.db.models import HistoricalCase  # noqa: E402
from app.db.seed import needs_reseed, seed_domain  # noqa: E402
from app.db.session import get_engine, init_db  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--domain", default="district")
ap.add_argument("--embedder", default=None, help="gemini | hash | sentence-transformers model (default: EMBEDDER setting)")
args = ap.parse_args()
engine = get_engine(get_settings())
init_db(engine)
domain = load_domain(args.domain, ROOT)
with Session(engine) as s:
    if needs_reseed(s, domain):
        seed_domain(s, domain)
    cases = list(s.exec(select(HistoricalCase)))
t0 = time.time()
name = args.embedder or get_settings().embedder
memory = CaseMemory.build(cases, get_embedder(name, api_key=get_settings().gemini_api_key))
out = ROOT / "data" / "indexes" / args.domain
memory.save(out)
print(f"indexed {len(memory)} cases with {name} in {time.time() - t0:.1f}s -> {out}")
