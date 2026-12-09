# Nyaya Setu

Agentic, multilingual (Marathi / Hindi / English) grievance redressal for HackFusion 4.0.
Spec: `START_PROMPT.md`. Hard rules: `CLAUDE.md`. Plan: `docs/plan.md`. API: `docs/API.md`.

## Setup (Windows)

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-core.txt
```

That is everything needed to run the app and the tests. There are no local ML models by default:

| Need | Default (core) | Optional extra (`requirements-optional.txt`) |
|---|---|---|
| Multilingual embeddings | Gemini embedding API (`EMBEDDER=gemini`, needs `GEMINI_API_KEY`); history is embedded once and cached in `data/indexes/`. Without a key the app falls back to the offline `HashEmbedder` | `sentence-transformers` (`EMBEDDER=intfloat/multilingual-e5-small`, CPU torch first) |
| Vector search | numpy cosine | none |
| Delay risk | numpy Kaplan-Meier per category, open cases censored | `lifelines` (same API) |
| FCAW weight calibration | numpy logistic regression | none |
| Evidence near-duplicates | numpy dHash | `pillow` to open image files |
| PII redaction | regex + cue phrases (always on, guaranteed path) | `presidio-analyzer` + spaCy for extra name detection |

```powershell
.venv\Scripts\python -m pip install -r requirements-optional.txt   # only if you want the extras
```

## Commands

- Backend: `cd backend && .venv\Scripts\uvicorn app.main:app --reload`
- Tests: `cd backend && .venv\Scripts\python -m pytest -q`
- Seed: `python scripts/seed.py --domain district`

## Metrics (synthetic data, district domain)

| Model | Metric | Value | Source |
|---|---|---|---|
| Routing (top-5 precedent majority) | leave-one-out department accuracy | 1.00 | `docs/metrics/routing_district.json` |
| Auditor conformal calibration | items (correct / wrong routes) | 921 (909 / 12), applied | `config/district/auditor_calibration.json` |
| Duplicates, automatic suggestion band (score >= 0.75) | precision / recall | 0.83 / 0.98 | `docs/metrics/duplicates.json` |
| Duplicates, including the LLM-judge band | precision / recall | 0.64 / 1.00 | `docs/metrics/duplicates.json` |
| Delay (Kaplan-Meier breach risk) | mean holdout C-index (5 splits) | 0.54 | `docs/metrics/delay.json` |

Notes:
- The C-index of 0.54 is barely above chance (0.5): the synthetic history has little learnable signal, so the
  category a case belongs to says little about which cases resolve first. That is why breach risk is blended with the FCAW
  `delay_risk` score, only moves watchdog checkpoints earlier, and is always shown as a recommendation. Expect it to
  improve on real history; re-run `scripts/train_delay.py` on the evaluation data.
- Every duplicate false positive in the automatic band is one of the deliberate near-miss items in the test set (same
  place, different issue). Duplicates are suggestions only; a human links them (RULE-4).

_Architecture, rules-to-code map and limitations are filled in during Phase 5._
