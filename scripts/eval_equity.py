"""Evaluate per-language (mr / hi / en) routing/category accuracy and duplicate recall on the test set.

Usage: python scripts/eval_equity.py --domain district
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.fcaw.profiles import load_profiles  # noqa: E402
from app.core.models.equity import evaluate_equity, render_equity_markdown  # noqa: E402
from app.db.seed import load_history  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    args = ap.parse_args()
    domain = load_domain(args.domain, ROOT)
    profiles, tiers = load_profiles(ROOT / "config" / "fcaw_profiles.yaml")
    cases, _ = load_history(domain)
    items = json.loads((ROOT / "data" / "test" / "multilingual_complaints.json").read_text(encoding="utf-8"))
    report = evaluate_equity(domain, cases, items, profiles, tiers)
    out = ROOT / "docs" / "metrics" / "equity.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_equity_markdown(report), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
