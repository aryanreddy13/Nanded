"""Calibrate FCAW weights where labels exist (plan Task 3.2) and report before/after metrics.

- delay_risk:   history, label = SLA breached (open cases count once they pass the SLA; younger open cases are
                censored and left out). Observable: dept_delay_history, complexity, similar_cases.
- closure_risk: history cases with citizen feedback, label = "Not satisfied" (proxy for a bad closure).
                Observable: citizen_signal, closure_speed_vs_norm.
- duplicate:    test-set pairs inside the narrowing (same department and taluka), label = same dup_group.
                Observable: semantic, geo, time.
Signals that the labelled data cannot observe keep their prior weight (calibrate.merge_partial). Every fit uses a
70/30 split; metrics are on the held-out 30%. Writes config/fcaw_profiles.calibrated.yaml (never overwrites the
illustrative file; switch with FCAW_PROFILE_PATH) and docs/metrics/calibration.md.

Usage: python scripts/calibrate_fcaw.py --domain district
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.fcaw.calibrate import evaluate, fit_weights, merge_partial  # noqa: E402
from app.core.fcaw.profiles import load_profiles  # noqa: E402
from app.core.models.delay import DelayModel, cases_from_history  # noqa: E402
from app.core.models.duplicates import geo_signal, grievance_cell, semantic_signal, time_signal  # noqa: E402
from app.core.models.embeddings import BM25Embedder  # noqa: E402
from app.db.models import Grievance  # noqa: E402
from app.domain.loader import load_domain, read_csv  # noqa: E402

RATED = ("Satisfied", "Partially satisfied", "Not satisfied")
MIN_AUC = 0.55  # below this the fitted weights are no better than chance on held-out data


def in_test(key: str, frac: float = 0.3) -> bool:
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < frac


def rel(value: float, values) -> float:
    top = max(values, default=0.0)
    return float(value) / top if top > 0 else 0.0


def _d(s: str) -> date | None:
    return date.fromisoformat(s[:10]) if s else None


# ---------------------------------------------------------------- datasets


def delay_data(hist: list[dict], as_of: date):
    names = ["dept_delay_history", "complexity", "similar_cases"]

    class R:
        def __init__(self, r):
            self.category_id, self.department_id, self.sla_days = r["category_id"], r["department_id"], int(r["sla_days"])
            self.submission_date, self.resolution_date = _d(r["submission_date"]), _d(r["resolution_date"])

    train = [h for h in hist if not in_test(h["grievance_id"])]
    model = DelayModel().fit(cases_from_history([R(h) for h in train], as_of))
    breach = defaultdict(list)
    rows = []
    for h in hist:
        sub, res, sla = _d(h["submission_date"]), _d(h["resolution_date"]), int(h["sla_days"])
        days = ((res or as_of) - sub).days
        if res is None and days <= sla:
            continue  # censored before the deadline: outcome unknown
        rows.append((h, int(days > sla)))
        if not in_test(h["grievance_id"]):
            breach[h["category_id"]].append(int(days > sla))
    X, y, test = [], [], []
    for h, label in rows:
        own = breach[h["category_id"]]
        if not in_test(h["grievance_id"]):  # leave-one-out on the training side
            n, k = len(own) - 1, sum(own) - label
        else:
            n, k = len(own), sum(own)
        X.append([rel(model.department_median.get(h["department_id"], 0.0), model.department_median.values()),
                  rel(model.category_median.get(h["category_id"], 0.0), model.category_median.values()),
                  k / n if n else 0.0])
        y.append(label)
        test.append(in_test(h["grievance_id"]))
    return names, np.array(X), np.array(y), np.array(test)


def closure_data(hist: list[dict], fast_fraction: float):
    names = ["citizen_signal", "closure_speed_vs_norm"]
    rows = [h for h in hist if h["citizen_feedback"] in RATED and h["resolution_date"]]
    train = [h for h in rows if not in_test(h["grievance_id"])]
    by_loc, by_cat, durations = defaultdict(list), defaultdict(list), defaultdict(list)
    for h in train:
        bad = int(h["citizen_feedback"] == "Not satisfied")
        by_loc[(h["category_id"], h["broad_location_locality"])].append(bad)
        by_cat[h["category_id"]].append(bad)
        durations[h["category_id"]].append((_d(h["resolution_date"]) - _d(h["submission_date"])).days)
    median = {c: float(np.median(v)) for c, v in durations.items()}
    X, y, test = [], [], []
    for h in rows:
        label = int(h["citizen_feedback"] == "Not satisfied")
        held = in_test(h["grievance_id"])
        loc = list(by_loc[(h["category_id"], h["broad_location_locality"])])
        cat = list(by_cat[h["category_id"]])
        if not held:  # leave-one-out
            loc.remove(label)
            cat.remove(label)
        pool = loc if len(loc) >= 3 else cat
        citizen = sum(pool) / len(pool) if len(pool) >= 3 else 0.0
        days = (_d(h["resolution_date"]) - _d(h["submission_date"])).days
        m = median.get(h["category_id"])
        r = days / m if m else 1.0
        speed = 1.0 if r <= fast_fraction else 0.0 if r >= 1 else (1 - r) / (1 - fast_fraction)
        X.append([citizen, speed])
        y.append(label)
        test.append(held)
    return names, np.array(X), np.array(y), np.array(test)


def duplicate_data(domain, history_texts: list[str]):
    names = ["semantic", "geo", "time"]
    items = json.loads((ROOT / "data" / "test" / "multilingual_complaints.json").read_text(encoding="utf-8"))
    base = datetime(2026, 11, 1, 10, tzinfo=timezone.utc)
    gs = []
    for it in items:
        cat = domain.categories.get(it["category_id"])
        if cat is None or cat.sensitive:
            continue
        g = Grievance(id=it["id"], domain=domain.name, category_id=cat.category_id,
                      department_id=cat.responsible_department_id, description=it["text"],
                      description_redacted=it["text"], english_text=it.get("english_text"), language=it["lang"],
                      taluka=it["taluka"], locality=it["locality"], priority="MEDIUM",
                      submitted_at=base + timedelta(days=it.get("day_offset") or 0), due_at=base)
        g.h3_cell = grievance_cell(g, domain)
        gs.append((g, it.get("dup_group") or None, cat.sla_days))
    emb = BM25Embedder().fit(history_texts)
    X, y, test = [], [], []
    for i, (a, ga, sla) in enumerate(gs):
        for b, gb, _ in gs[i + 1:]:
            if a.department_id != b.department_id or a.taluka.casefold() != b.taluka.casefold():
                continue
            X.append([semantic_signal(a, b, emb), geo_signal(a, b), time_signal(a, b, sla)])
            y.append(int(ga is not None and ga == gb))
            test.append(in_test(min(a.id, b.id) + max(a.id, b.id)))
    return names, np.array(X), np.array(y), np.array(test)


# ---------------------------------------------------------------- report


def calibrate(function, names, X, y, test, prior_profile, note):
    prior_obs = {n: prior_profile[n] for n in names}
    fitted = fit_weights(X[~test], y[~test], names, prior={n: w / sum(prior_obs.values()) for n, w in prior_obs.items()})
    before = evaluate(prior_obs, X[test], y[test], names)
    after = evaluate(fitted, X[test], y[test], names)
    weights = merge_partial(prior_profile, fitted)
    if after["auc"] is None or after["auc"] < MIN_AUC:  # the fit does not discriminate: do not adopt it
        weights = dict(prior_profile)
        note += f" Fitted weights rejected (held-out AUC {after['auc']} < {MIN_AUC}): illustrative weights kept."
    return {"function": function, "n_train": int((~test).sum()), "n_test": int(test.sum()),
            "positives": int(y.sum()), "before": before, "after": after, "observed": names,
            "prior": prior_profile, "calibrated": {k: round(v, 4) for k, v in weights.items()}, "note": note}


def write_yaml(path: Path, tiers, profiles: dict, results: list[dict]) -> None:
    lines = ["# FCAW weights fitted by scripts/calibrate_fcaw.py (logistic regression, numpy). Generated; do not edit.",
             "# Functions without labels keep the illustrative weights. Select with FCAW_PROFILE_PATH.",
             "illustrative: false",
             f"tiers: {{medium: {tiers.medium}, high: {tiers.high}, critical: {tiers.critical}}}",
             "functions:"]
    calibrated = {r["function"]: r["calibrated"] for r in results}
    for fn, prof in profiles.items():
        w = calibrated.get(fn, prof.weights)
        total = sum(w.values())
        body = ", ".join(f"{k}: {v / total!r}" for k, v in w.items())  # full precision: weights must sum to 1
        lines.append(f"  {fn}: {{{body}}}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_md(path: Path, results: list[dict], domain: str) -> None:
    out = [f"# FCAW calibration report ({domain})", "",
           "Generated by `scripts/calibrate_fcaw.py`. Held-out 30% split; AUC (higher is better) and Brier score "
           "(lower is better) of the FCAW score on the observable signals, before (illustrative weights) and after "
           "(fitted). Weights are recommendations; the calibrated file is not live until selected with "
           "`FCAW_PROFILE_PATH=config/fcaw_profiles.calibrated.yaml`.", "",
           "| Function | Train / test | Positives | AUC before → after | Brier before → after |",
           "|---|---|---|---|---|"]
    for r in results:
        out.append(f"| {r['function']} | {r['n_train']} / {r['n_test']} | {r['positives']} | "
                   f"{r['before']['auc']} → {r['after']['auc']} | {r['before']['brier']} → {r['after']['brier']} |")
    out.append("")
    for r in results:
        out += [f"## {r['function']}", "", r["note"], "", "| Signal | Illustrative | Calibrated |", "|---|---|---|"]
        for k, v in r["prior"].items():
            mark = "" if k in r["observed"] else " (not observable, kept)"
            out.append(f"| {k}{mark} | {v:.3f} | {r['calibrated'][k]:.3f} |")
        out.append("")
    out.append("Synthetic data: the history has little learnable signal for delay (see README, C-index 0.54), so "
               "small or negative gains are expected there; re-run on the evaluation data.")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    args = ap.parse_args()
    domain = load_domain(args.domain, ROOT)
    profiles, tiers = load_profiles(ROOT / "config" / "fcaw_profiles.yaml")
    hist = [r for _, r in read_csv(domain.history_path)]
    as_of = max(_d(h["submission_date"]) for h in hist)
    results = [
        calibrate("delay_risk", *delay_data(hist, as_of), profiles["delay_risk"].weights,
                  "Label: SLA breached (history). current_workload and sla_remaining are not recorded in history."),
        calibrate("closure_risk", *closure_data(hist, domain.closure.fast_closure_fraction),
                  profiles["closure_risk"].weights,
                  "Label: citizen feedback 'Not satisfied' (proxy). Evidence, geo/time and officer reliability "
                  "are not recorded in history and keep their weights."),
        calibrate("duplicate", *duplicate_data(domain, [h["complaint_text"] for h in hist]),
                  profiles["duplicate"].weights,
                  "Label: same dup_group in the multilingual test set, pairs inside the narrowing (same department "
                  "and taluka), BM25 over English renderings."),
    ]
    write_yaml(ROOT / "config" / "fcaw_profiles.calibrated.yaml", tiers, profiles, results)
    (ROOT / "docs" / "metrics").mkdir(parents=True, exist_ok=True)
    write_md(ROOT / "docs" / "metrics" / "calibration.md", results, args.domain)
    for r in results:
        print(f"{r['function']}: n={r['n_train']}/{r['n_test']} AUC {r['before']['auc']} -> {r['after']['auc']}, "
              f"Brier {r['before']['brier']} -> {r['after']['brier']}")


if __name__ == "__main__":
    main()
