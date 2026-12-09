# Nyaya Setu

Agentic, multilingual (Marathi / Hindi / English) grievance redressal for HackFusion 4.0.
Spec: `START_PROMPT.md`. Hard rules: `CLAUDE.md`. Plan: `docs/plan.md`. API: `docs/API.md`.

## Setup (Windows)

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-core.txt
```

ML extras (needed from Phase 1 retrieval onward; tests don't need them):

```powershell
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-ml.txt
```

## Commands

- Backend: `cd backend && .venv\Scripts\uvicorn app.main:app --reload`
- Tests: `cd backend && .venv\Scripts\python -m pytest -q`
- Seed: `python scripts/seed.py --domain district`

_Architecture, rules-to-code map, metrics and limitations are filled in during Phase 5._
