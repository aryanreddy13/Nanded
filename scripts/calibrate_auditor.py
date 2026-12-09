"""Fit the auditor's conformal calibrator on history (leave-one-out) and report routing accuracy.

Offline proxy for the runtime routing_confidence score: classifier_conf = top precedent similarity,
auditor_agreement = precedent_agreement = share of the top-5 precedents in the majority department.
correct = majority department equals the case's actual department.
Plus the multilingual test set (english_text, translate-then-match): every non-sensitive item proposes its true
department (correct) and every `wrong_route` item also proposes its labelled wrong department (wrong), so the
calibrator sees both outcomes (plan Decision 5).

Usage: python scripts/calibrate_auditor.py --domain district [--embedder hash|intfloat/multilingual-e5-small]
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.auditor import ConformalCalibrator, RoutingSample, routing_samples  # noqa: E402
from app.core.fcaw.profiles import load_profiles  # noqa: E402
from app.core.fcaw.scorer import score  # noqa: E402
from app.core.models.case_memory import CaseMemory  # noqa: E402
from app.core.models.case_memory_store import load_or_build  # noqa: E402
from app.db.models import HistoricalCase  # noqa: E402
from app.db.seed import needs_reseed, seed_domain  # noqa: E402
from app.db.session import get_engine, init_db  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402


def test_set_samples(domain) -> list[RoutingSample]:
    path = ROOT / "data" / "test" / "multilingual_complaints.json"
    if domain.name != "district" or not path.exists():
        return []
    out = []
    for item in json.loads(path.read_text(encoding="utf-8")):
        cat = domain.categories[item["category_id"]]
        if cat.sensitive:  # sensitive text never enters the LLM auditor path
            continue
        out.append(RoutingSample(text=item["english_text"], proposed_department_id=cat.responsible_department_id,
                                 correct=True))
        if item.get("wrong_route"):
            out.append(RoutingSample(text=item["english_text"],
                                     proposed_department_id=item["wrong_route"]["department_id"], correct=False))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    ap.add_argument("--embedder", default=get_settings().embedder)
    args = ap.parse_args()
    domain = load_domain(args.domain, ROOT)
    engine = get_engine(get_settings())
    init_db(engine)
    with Session(engine) as s:
        if needs_reseed(s, domain):
            seed_domain(s, domain)
        cases = list(s.exec(select(HistoricalCase)))
    profiles, tiers = load_profiles(ROOT / "config" / "fcaw_profiles.yaml")
    settings = get_settings().model_copy(update={"embedder": args.embedder})
    memory = load_or_build(domain, settings, engine, allow_remote_build=True)  # reuses the cached index (embeds history once)
    scores, correct = [], []
    for c in cases:
        hits = [h for h in memory.similar(c.complaint_text, k=6) if h.grievance_id != c.grievance_id][:5]
        if not hits:
            continue
        dept, n = Counter(h.department_id for h in hits).most_common(1)[0]
        agreement = n / len(hits)
        raw = score("routing_confidence", {"classifier_conf": max(0.0, hits[0].similarity),
                                           "auditor_agreement": agreement, "precedent_agreement": agreement},
                    profiles, tiers).score
        scores.append(raw)
        correct.append(dept == c.department_id)
    if not correct:
        sys.exit("no history cases to calibrate on; seed the domain first")
    history_n, history_correct = len(correct), sum(correct)
    t_scores, t_correct = routing_samples(memory, test_set_samples(domain), profiles, tiers)
    scores += t_scores
    correct += t_correct
    cal = ConformalCalibrator.fit(scores, correct)
    cal.save(ROOT / "config" / args.domain / "auditor_calibration.json")
    accuracy = history_correct / history_n
    report = {"domain": args.domain, "embedder": args.embedder, "cases": history_n,
              "precedent_majority_routing_accuracy": round(accuracy, 4),
              "calibration_items": len(correct), "calibration_correct": cal.n_correct,
              "calibration_wrong": cal.n_wrong, "calibration_status": cal.status,
              "note": "accuracy: leave-one-out on history, department via top-5 precedent majority vote; "
                      "calibration adds the test set's true routes and labelled wrong routes"}
    (ROOT / "docs" / "metrics").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs" / "metrics" / f"routing_{args.domain}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
