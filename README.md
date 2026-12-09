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

_Architecture, rules-to-code map, metrics and limitations are filled in during Phase 5._
