"""Per-language (mr/hi/en) equity metrics: routing/category accuracy and duplicate recall."""
import json

from app.config import REPO_ROOT
from app.core.fcaw.profiles import load_profiles
from app.core.models.equity import evaluate_equity, render_equity_markdown
from app.db.seed import load_history
from app.domain.loader import load_domain


def test_equity_metrics_per_language():
    domain = load_domain("district", REPO_ROOT)
    profiles, tiers = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
    cases, _ = load_history(domain)
    items = json.loads((REPO_ROOT / "data" / "test" / "multilingual_complaints.json").read_text(encoding="utf-8"))

    report = evaluate_equity(domain, cases, items, profiles, tiers)
    assert report["items"] == 120
    langs = report["languages"]
    assert set(langs) == {"mr", "hi", "en"}
    for code in ("mr", "hi", "en"):
        row = langs[code]
        assert row["items"] >= 39
        assert 0.5 <= row["category_accuracy"] <= 1.0
        assert 0.5 <= row["routing_accuracy"] <= 1.0
        assert row["dup_recall_auto"] >= 0.9
        assert row["dup_recall_band"] >= 0.95
        assert row["dup_item_recall_band"] == 1.0
    assert report["gaps"]["dup_recall_band_gap"] == 0.0

    md = render_equity_markdown(report)
    assert "| `mr` |" in md and "| `hi` |" in md and "| `en` |" in md
    assert "Routing" in md and "Duplicate recall" in md
