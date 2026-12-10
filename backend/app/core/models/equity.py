"""Per-language equity metrics on the multilingual test set (mr / hi / en).

Evaluates two parity dimensions offline with BM25 over `english_text` (translate-then-match):
1. Category and department routing accuracy via top-k CaseMemory precedent majority vote.
2. Duplicate recall (pair-level and item-level) in the auto band (>= suggest) and with the human-review band.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, SQLModel, create_engine

from app.core.fcaw.profiles import Profile, Tiers
from app.core.models.case_memory import CaseMemory
from app.core.models.duplicates import assess, fingerprint
from app.core.models.embeddings import BM25Embedder
from app.db.models import Grievance, GrievanceStatus, HistoricalCase
from app.domain.models import DomainConfig

LANGS = ("mr", "hi", "en")
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


def _eval_routing_category(domain: DomainConfig, memory: CaseMemory, items: list[dict], k: int) -> dict[str, dict]:
    counts: dict[str, dict[str, int]] = {lang: {"items": 0, "cat_ok": 0, "dept_ok": 0} for lang in LANGS}
    for item in items:
        lang = item["lang"]
        if lang not in counts:
            continue
        cat = domain.categories[item["category_id"]]
        hits = memory.similar(item.get("english_text") or item["text"], k=k)
        pred_cat = Counter(h.category_id for h in hits).most_common(1)[0][0] if hits else None
        pred_dept = Counter(h.department_id for h in hits).most_common(1)[0][0] if hits else None
        counts[lang]["items"] += 1
        counts[lang]["cat_ok"] += int(pred_cat == cat.category_id)
        counts[lang]["dept_ok"] += int(pred_dept == cat.responsible_department_id)
    return counts


def _eval_duplicate_recall(domain: DomainConfig, emb: BM25Embedder, items: list[dict],
                           profiles: dict[str, Profile], tiers: Tiers) -> dict[str, dict]:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    ordered = sorted(items, key=lambda i: (i["day_offset"], i["id"]))
    lang_of = {i["id"]: i["lang"] for i in items}
    truth_group: dict[str, str | None] = {}
    pred_auto, pred_band = set(), set()

    with Session(engine) as session:
        for idx, item in enumerate(ordered):
            gid = item["id"]
            cat = domain.categories[item["category_id"]]
            truth_group[gid] = None if cat.sensitive else item.get("dup_group")
            at = NOW + timedelta(days=item["day_offset"])
            g = Grievance(
                id=gid, domain=domain.name, category_id=cat.category_id,
                department_id=cat.responsible_department_id, description=item["text"],
                description_redacted=item["text"], english_text=item.get("english_text"),
                language=item["lang"], taluka=item["taluka"], locality=item["locality"],
                priority="MEDIUM", status=GrievanceStatus.ASSIGNED, sensitive=cat.sensitive,
                submitted_at=at, due_at=at + timedelta(days=cat.sla_days), citizen_hmac=f"citizen-{idx}",
            )
            fingerprint(g, domain)
            session.add(g)
            session.commit()
            for o in assess(session, g, domain, emb, profiles, tiers, judge=None, limit=None):
                if o.outcome == "suggest":
                    pair = tuple(sorted((o.grievance_id, o.candidate_id)))
                    pred_band.add(pair)
                    if o.fcaw.score >= domain.duplicates.suggest_threshold:
                        pred_auto.add(pair)

    by_group: dict[str, list[str]] = defaultdict(list)
    for gid, grp in truth_group.items():
        if grp:
            by_group[grp].append(gid)
    truth = {tuple(sorted((a, b))) for ids in by_group.values() for i, a in enumerate(ids) for b in ids[i + 1:]}

    out: dict[str, dict] = {}
    for lang in LANGS:
        lang_pairs = {p for p in truth if lang_of[p[0]] == lang or lang_of[p[1]] == lang}
        tp_auto = len(pred_auto & lang_pairs)
        tp_band = len(pred_band & lang_pairs)
        dup_items = [gid for gid, grp in truth_group.items() if grp and lang_of[gid] == lang]
        item_auto = sum(1 for gid in dup_items if any(gid in p for p in (pred_auto & truth)))
        item_band = sum(1 for gid in dup_items if any(gid in p for p in (pred_band & truth)))
        out[lang] = {
            "dup_true_pairs": len(lang_pairs),
            "dup_tp_auto": tp_auto,
            "dup_recall_auto": round(tp_auto / len(lang_pairs), 4) if lang_pairs else 0.0,
            "dup_tp_band": tp_band,
            "dup_recall_band": round(tp_band / len(lang_pairs), 4) if lang_pairs else 0.0,
            "dup_items": len(dup_items),
            "dup_item_recall_auto": round(item_auto / len(dup_items), 4) if dup_items else 0.0,
            "dup_item_recall_band": round(item_band / len(dup_items), 4) if dup_items else 0.0,
        }
    return out


def evaluate_equity(domain: DomainConfig, cases: list[HistoricalCase], items: list[dict],
                    profiles: dict[str, Profile], tiers: Tiers, *, k: int = 5) -> dict:
    """Compute routing/category accuracy and duplicate recall per language (mr / hi / en)."""
    emb = BM25Embedder().fit([c.complaint_text for c in cases])
    memory = CaseMemory.build(cases, emb)
    rc = _eval_routing_category(domain, memory, items, k)
    dup = _eval_duplicate_recall(domain, emb, items, profiles, tiers)

    languages: dict[str, dict] = {}
    for lang in LANGS:
        n = rc[lang]["items"]
        languages[lang] = {
            "items": n,
            "category_correct": rc[lang]["cat_ok"],
            "category_accuracy": round(rc[lang]["cat_ok"] / n, 4) if n else 0.0,
            "routing_correct": rc[lang]["dept_ok"],
            "routing_accuracy": round(rc[lang]["dept_ok"] / n, 4) if n else 0.0,
            **dup[lang],
        }

    def gap(key: str) -> float:
        vals = [languages[lang][key] for lang in LANGS]
        return round(max(vals) - min(vals), 4)

    return {
        "domain": domain.name,
        "items": len(items),
        "embedder": "bm25 over english_text (translate-then-match)",
        "k": k,
        "languages": languages,
        "gaps": {
            "category_accuracy_gap": gap("category_accuracy"),
            "routing_accuracy_gap": gap("routing_accuracy"),
            "dup_recall_auto_gap": gap("dup_recall_auto"),
            "dup_recall_band_gap": gap("dup_recall_band"),
        },
        "note": "offline parity check on the 120-item multilingual test set using BM25 over english_text; "
                "routing/category via top-5 precedent majority vote; sensitive cases excluded from duplicate pairs (RULE-1)",
    }


def render_equity_markdown(report: dict) -> str:
    """Format an equity report dictionary as Markdown for docs/metrics/equity.md."""
    langs = report["languages"]
    gaps = report["gaps"]
    lines = [
        f"# Multilingual equity report ({report['domain']})",
        "",
        f"Generated by `scripts/eval_equity.py` on the {report['items']}-item multilingual test set "
        f"(`data/test/multilingual_complaints.json`) using `{report['embedder']}`.",
        "",
        "## Routing & category accuracy per language",
        "",
        "Top-5 precedent majority vote from `CaseMemory` (`english_text` -> historical `complaint_text`).",
        "",
        "| Language | Items | Category accuracy | Routing (dept) accuracy |",
        "|---|---|---|---|",
    ]
    for lang in LANGS:
        r = langs[lang]
        lines.append(
            f"| `{lang}` | {r['items']} | {r['category_accuracy']:.4f} ({r['category_correct']}/{r['items']}) "
            f"| {r['routing_accuracy']:.4f} ({r['routing_correct']}/{r['items']}) |"
        )
    lines.extend([
        "",
        f"- **Max language gap:** category `{gaps['category_accuracy_gap']:.4f}`, routing `{gaps['routing_accuracy_gap']:.4f}`",
        "",
        "## Duplicate recall per language",
        "",
        "Pairwise recall over true duplicate pairs involving each language (sensitive pairs excluded per `RULE-1`), "
        "plus item-level recall (duplicate items matched to at least one true partner).",
        "",
        "| Language | True pairs | Auto-band recall (`>= suggest`) | +Human-review band recall | Item-level recall (+band) |",
        "|---|---|---|---|---|",
    ])
    for lang in LANGS:
        r = langs[lang]
        lines.append(
            f"| `{lang}` | {r['dup_true_pairs']} | {r['dup_recall_auto']:.4f} ({r['dup_tp_auto']}/{r['dup_true_pairs']}) "
            f"| {r['dup_recall_band']:.4f} ({r['dup_tp_band']}/{r['dup_true_pairs']}) "
            f"| {r['dup_item_recall_band']:.4f} ({r['dup_items']}/{r['dup_items']}) |"
        )
    lines.extend([
        "",
        f"- **Max language gap:** auto-band `{gaps['dup_recall_auto_gap']:.4f}`, +human-review band `{gaps['dup_recall_band_gap']:.4f}`",
        "",
        f"> {report['note']}",
        "",
    ])
    return "\n".join(lines)
