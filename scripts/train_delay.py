"""Fit the Kaplan-Meier delay model on a domain's history and report holdout concordance.

Open cases are right-censored (plan Decision 3: numpy KM, not CoxPH). Writes the model to
data/indexes/<domain>/delay.json and metrics to docs/metrics/delay.json. The API refits the same model at startup.

Usage: python scripts/train_delay.py --domain district
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.models.delay import DelayModel, cases_from_history, holdout_c_index, mean_holdout_c_index  # noqa: E402
from app.domain.loader import load_domain, read_csv  # noqa: E402


class Row:
    def __init__(self, r: dict):
        self.category_id, self.department_id, self.sla_days = r["category_id"], r["department_id"], int(r["sla_days"])
        self.submission_date = date.fromisoformat(r["submission_date"][:10])
        self.resolution_date = date.fromisoformat(r["resolution_date"][:10]) if r.get("resolution_date") else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    ap.add_argument("--as-of", default=None, help="censoring date for open cases (default: the history snapshot, i.e. the last submission date)")
    args = ap.parse_args()
    domain = load_domain(args.domain, ROOT)
    hist = [Row(r) for _, r in read_csv(domain.history_path)]
    as_of = date.fromisoformat(args.as_of) if args.as_of else max(h.submission_date for h in hist)
    rows = cases_from_history(hist, as_of)
    model = DelayModel().fit(rows)
    out = ROOT / "data" / "indexes" / args.domain
    out.mkdir(parents=True, exist_ok=True)
    (out / "delay.json").write_text(model.to_json(), encoding="utf-8")
    splits = {str(s): round(holdout_c_index(rows, 0.2, s), 4) for s in range(5)}
    report = {"domain": args.domain, "model": "Kaplan-Meier per category (pooled fallback), numpy",
              "cases": len(rows), "censored_open_cases": sum(1 for r in rows if not r["resolved"]),
              "as_of": as_of.isoformat(), "min_cases_per_stratum": model.min_cases,
              "strata": sorted(k for k in model.curves if k != "__all__"),
              "c_index_holdout_20pct_mean": round(mean_holdout_c_index(rows, 0.2, range(5)), 4),
              "c_index_by_split": splits,
              "note": "concordance of predicted median time-to-resolution vs actual on 20% holdouts; 0.5 = chance. "
                      "Synthetic history: category is the only usable covariate, so expect modest discrimination."}
    (ROOT / "docs" / "metrics").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs" / "metrics" / "delay.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "strata"}))


if __name__ == "__main__":
    main()
