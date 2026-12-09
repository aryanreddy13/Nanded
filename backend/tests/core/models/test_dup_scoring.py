"""Task 2.2: FCAW duplicate scoring, LLM judge band, sensitive pattern alerts, and test-set precision/recall."""
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import h3
import numpy as np
import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT
from app.core.fcaw.profiles import load_profiles
from app.core.models.duplicates import assess, cell_for, decide, fingerprint, geo_signal, score_pair, time_signal
from app.core.models.embeddings import BM25Embedder
from app.db.models import Grievance, GrievanceStatus
from app.domain.loader import load_domain
from app.llm.base import LLMError
from app.llm.schemas import DuplicateJudgeLLM

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
PLAIN = next(c for c in DOMAIN.categories.values() if not c.sensitive)
SENSITIVE = next(c for c in DOMAIN.categories.values() if c.sensitive)


def _fcaw(value):
    """An FCAW duplicate result with a given total (semantic carries it, geo/time fixed)."""
    # 0.45*s + 0.35*1 + 0.20*1 = value  ->  s = (value - 0.55) / 0.45 ; for value < 0.55 use geo=0
    if value >= 0.55:
        return score_pair_signals(semantic=(value - 0.55) / 0.45, geo=1.0, time=1.0)
    return score_pair_signals(semantic=0.0, geo=value / 0.35, time=0.0)


def score_pair_signals(**signals):
    from app.core.fcaw.scorer import score
    return score("duplicate", signals, PROFILES, TIERS)


class Judge:
    def __init__(self, result=None, error=None):
        self.calls, self.result, self.error = 0, result, error

    def __call__(self, a, b):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


SAME = DuplicateJudgeLLM(same_issue=True, confidence=0.9, reasoning_summary="same pothole")
DIFF = DuplicateJudgeLLM(same_issue=False, confidence=0.9, reasoning_summary="different issue")


def test_threshold_bands():
    j = Judge(SAME)
    assert decide(_fcaw(0.80), lambda: j(None, None), DOMAIN.duplicates)[0] == "suggest" and j.calls == 0
    assert decide(_fcaw(0.65), lambda: j(None, None), DOMAIN.duplicates)[0] == "suggest" and j.calls == 1
    assert decide(_fcaw(0.55), lambda: j(None, None), DOMAIN.duplicates)[0] == "new_incident" and j.calls == 1


def test_judge_says_different_in_band_is_new_incident():
    j = Judge(DIFF)
    outcome, judged = decide(_fcaw(0.65), lambda: j(None, None), DOMAIN.duplicates)
    assert outcome == "new_incident" and judged == DIFF


def test_judge_failure_in_band_still_suggests_for_human():
    j = Judge(error=LLMError("429"))
    outcome, judged = decide(_fcaw(0.65), lambda: j(None, None), DOMAIN.duplicates)
    assert outcome == "suggest" and judged is None


def test_geo_and_time_signals():
    loc = next(l for l in DOMAIN.localities if l.taluka == "Loha")
    c = cell_for(loc.lat, loc.lon, 8)
    n = next(iter(h3.grid_ring(c, 1)))

    def g(cell=None, taluka="Loha", locality="Loha Town", at=NOW):
        return Grievance(id="x", domain="d", description="x", description_redacted="x", language="en", taluka=taluka,
                         locality=locality, h3_cell=cell, priority="LOW", due_at=at, submitted_at=at)
    assert geo_signal(g(c), g(c)) == 1.0
    assert geo_signal(g(c), g(n)) == 0.6
    assert geo_signal(g(None), g(None)) == 0.4                       # same locality, no cells
    assert geo_signal(g(None), g(None, locality="Malgund")) == 0.2   # same taluka only
    assert geo_signal(g(None), g(None, taluka="Kinwat", locality="Islapur")) == 0.0
    assert time_signal(g(at=NOW), g(at=NOW), sla_days=5) == 1.0
    assert time_signal(g(at=NOW), g(at=NOW + timedelta(days=5)), sla_days=5) == pytest.approx(0.5)
    assert time_signal(g(at=NOW), g(at=NOW + timedelta(days=20)), sla_days=5) == 0.0


class GroupEmbedder:
    """Maps texts to vectors by a lookup: texts in the same dup_group get identical vectors (language-blind)."""

    def __init__(self, groups: dict[str, str]):
        self.groups, self.dim = groups, 64

    def embed(self, texts, kind):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            out[i, hash(self.groups.get(t, t)) % self.dim] = 1.0
        return out


def _session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _add(s, gid, item, cat=None, citizen=None, at=None):
    cat = cat or DOMAIN.categories[item["category_id"]]
    g = Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                  description=item["text"], description_redacted=item["text"], english_text=item.get("english_text"),
                  language=item["lang"], taluka=item["taluka"], locality=item["locality"], priority="MEDIUM",
                  status=GrievanceStatus.ASSIGNED, sensitive=cat.sensitive, submitted_at=at or NOW,
                  due_at=(at or NOW) + timedelta(days=cat.sla_days), citizen_hmac=citizen)
    fingerprint(g, DOMAIN)
    s.add(g)
    s.commit()
    return g


def _items():
    return json.loads((REPO_ROOT / "data/test/multilingual_complaints.json").read_text(encoding="utf-8"))


def test_cross_language_dup_scores_high():
    """Raw (untranslated) hi and mr texts of one group score as duplicates when the embedder is language-blind."""
    items = [i for i in _items() if i["dup_group"] == "g01"]
    emb = GroupEmbedder({i["text"]: "g01" for i in items})
    s = _session()
    a = _add(s, "NS-1", {**items[1], "english_text": None})
    b = _add(s, "NS-2", {**items[2], "english_text": None})
    fcaw = score_pair(a, b, emb, PROFILES, TIERS, DOMAIN)
    assert fcaw.score >= DOMAIN.duplicates.suggest_threshold
    assert fcaw.label == "recommendation"


def test_sensitive_pair_raises_pattern_alert_only():
    s = _session()
    item = {"text": "x", "english_text": "same wire sparking near fort road", "lang": "en", "taluka": "Kandhar",
            "locality": "Kandhar Town", "category_id": SENSITIVE.category_id}
    _add(s, "NS-1", item)
    g = _add(s, "NS-2", item)
    judge = Judge(SAME)
    emb = BM25Embedder().fit(["same wire sparking near fort road", "pothole road"])
    out = assess(s, g, DOMAIN, emb, PROFILES, TIERS, judge)
    assert [o.outcome for o in out] == ["pattern_alert"]
    assert judge.calls == 0  # sensitive text never goes to the LLM judge


def test_ai_suggestions_are_top_n_by_score():
    s = _session()
    item = {"text": "x", "english_text": "big potholes main road bus stand", "lang": "en", "taluka": "Loha",
            "locality": "Loha Town", "category_id": PLAIN.category_id}
    for k in range(5):
        _add(s, f"NS-{k}", item)
    g = _add(s, "NS-9", item)
    emb = BM25Embedder().fit(["big potholes main road bus stand", "garbage"])
    out = [o for o in assess(s, g, DOMAIN, emb, PROFILES, TIERS, Judge(SAME)) if o.outcome == "suggest"]
    assert len(out) == DOMAIN.duplicates.max_suggestions


def _history_texts():
    with DOMAIN.history_path.open(encoding="utf-8-sig") as f:
        return [r["complaint_text"] for r in csv.DictReader(f)]


def evaluate_test_set():
    """Submit every test item in day_offset order (distinct citizens) and score it against earlier ones.
    Returns pair-level metrics for the automatic band (>= suggest) and with the human-review band included."""
    emb = BM25Embedder().fit(_history_texts())
    items = sorted(_items(), key=lambda i: (i["day_offset"], i["id"]))
    s = _session()
    truth_group = {}
    predicted_auto, predicted_band = set(), set()
    for n, item in enumerate(items):
        gid = item["id"]
        truth_group[gid] = None if DOMAIN.categories[item["category_id"]].sensitive else item["dup_group"]
        g = _add(s, gid, item, citizen=f"citizen-{n}", at=NOW + timedelta(days=item["day_offset"]))
        for o in assess(s, g, DOMAIN, emb, PROFILES, TIERS, judge=None, limit=None):
            if o.outcome == "suggest":
                pair = tuple(sorted((o.grievance_id, o.candidate_id)))
                predicted_band.add(pair)
                if o.fcaw.score >= DOMAIN.duplicates.suggest_threshold:
                    predicted_auto.add(pair)
    by_group = defaultdict(list)
    for gid, grp in truth_group.items():
        if grp:
            by_group[grp].append(gid)
    truth = {tuple(sorted((a, b))) for ids in by_group.values() for i, a in enumerate(ids) for b in ids[i + 1:]}

    def metrics(pred):
        tp = len(pred & truth)
        return {"predicted_pairs": len(pred), "true_pairs": len(truth), "true_positives": tp,
                "precision": round(tp / len(pred), 4) if pred else 0.0,
                "recall": round(tp / len(truth), 4) if truth else 0.0}
    return {"items": len(items), "embedder": "bm25 over english_text (translate-then-match)",
            "auto_band_ge_suggest": metrics(predicted_auto),
            "with_human_review_band": metrics(predicted_band),
            "thresholds": DOMAIN.duplicates.model_dump(),
            "note": "pairwise over the 120-item multilingual test set; judge band counted as suggested "
                    "(LLM judge off, human decides); sensitive pairs excluded (pattern alerts)"}


def test_eval_precision_recall_on_test_set():
    report = evaluate_test_set()
    out = REPO_ROOT / "docs" / "metrics" / "duplicates.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    band = report["with_human_review_band"]
    assert band["recall"] >= 0.8, report
    assert band["precision"] >= 0.6, report
    assert report["auto_band_ge_suggest"]["precision"] >= 0.8, report
