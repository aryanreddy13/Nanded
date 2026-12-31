# CLAUDE.md: project rules (HackFusion 4.0 grievance redressal)

Agentic grievance redressal system. Full spec: `START_PROMPT.md` and `docs/HackFusion_USP_Blueprint_v2.pdf`. Plan of record: `docs/plan.md`.

## Hard rules (never break, enforce in code + tests)
1. Sensitive cases (`sensitive=True` in the Category Master) are never auto-closed. Enforced by the deterministic policy engine, not by prompts.
2. `sensitive` and `identity_hiding` come from the Category Master CSV. No hard-coded category lists.
3. AI never rejects a grievance or decides legal liability.
4. Duplicates are suggestions. Link to an incident only after human approval. Never merge or delete grievance records; each keeps its own ID, history and notifications.
5. Every AI action is logged in the hash-chained ledger as `AI_SYSTEM` (model, confidence, timestamp, reasoning summary, tool, record, policy rule, decision). Human actions as `HUMAN`.
6. No PII, exact GPS or raw attachments in Langfuse, logs or public dashboards. Redaction runs in the Langfuse `mask` function; if redaction fails, drop the trace. Log decision summaries, never chain-of-thought or raw prompts.
7. Scores, summaries, image checks and department recommendations are recommendations; label them so.
8. AI makes the first assignment to a department only. It never transfers a case afterwards. A department may transfer its own case with a reason; repeated or confidential transfers need the supervisor.
9. Never contact placeholder emails/webhooks. Notifications go through mock channels only.
10. Priority = severity + urgency + distinct affected citizens, not raw submission count.
11. The CSVs are the source of truth; evaluation uses unseen data, so all domain logic is config-driven (`config/district`, `config/college`).
12. When the AI is unsure, or no department can be identified, the supervisor decides (`assignment.unsure_goes_to: department` in `domain.yaml` lets the best-scoring department check the case by accepting or transferring it instead). The AI never closes or rejects because of low confidence.

## Process
- Superpowers for process: brainstorming (only for open decisions) → writing-plans → TDD → verification-before-completion → requesting-code-review.
- ECC for specialist checks: `/code-review`, `/security-scan`, `/build-fix`, Python/TypeScript rules.
- Stop at the end of each phase: show test output, commit, wait for approval.

## Stack
Python 3.11 · FastAPI · SQLModel/SQLite · LangGraph · Langfuse · Gemini embeddings (sentence-transformers optional) + numpy cosine · h3 · numpy Kaplan-Meier (lifelines optional) · numpy logistic regression · networkx · regex redaction (Presidio optional) · hashlib/hmac · numpy dHash · APScheduler · React + Vite + TS + Tailwind + Leaflet · pytest/vitest.

## Voice
Reference repo: `C:\Users\DANISH JAIN\Downloads\Multilingual-Voice-Transcriber-and-Translator-main`. Reuse the STT → translate → TTS pipeline idea in `backend/app/voice/` behind provider interfaces. Do not copy the PyQt5 GUI. Languages: mr, hi, en.

## Commands (keep updated)
- Setup: `cd backend && py -3.11 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-core.txt` (heavy ML is optional: `requirements-optional.txt`, see README)
- Embedding index (once, before the server, for `EMBEDDER=gemini`/`openai`): `backend/.venv/Scripts/python scripts/build_index.py --domain district` (cached in `data/indexes/`, keyed by history CSV; startup only loads it)
- Backend: `cd backend && .venv/Scripts/uvicorn app.main:app --reload` (seeds an empty DB on startup)
- Tests: `cd backend && .venv/Scripts/python -m pytest -q` (no network, no models)
- Seed: `backend/.venv/Scripts/python scripts/seed.py --domain district [--reset]`
- Synthetic data: `backend/.venv/Scripts/python scripts/gen_synthetic.py --domain district`
- Langfuse check: `backend/.venv/Scripts/python scripts/trace_smoke.py` (needs keys in `.env`)
- Docker: `docker compose up -d` (api :8000)
- Department logins: `cd backend && .venv/Scripts/python -m app.set_password --all` (demo: one password for all; `--account D002` for one login ID; `--missing` for accounts without one; reads `OFFICER_PASSWORD` or asks)
- Departments (one login each, no individual officers): `backend/.venv/Scripts/python scripts/demo_departments.py [--keep PORT]`; weights, limits and `accounts.login_ids` (`supervisor_first`: D001 is the supervisor, D002 the first department) in `config/<domain>/domain.yaml`; tests `tests/handover`
- Same problem, one case: `backend/.venv/Scripts/python scripts/demo_same_problem.py [--keep PORT]` (50 citizens, private DB, real server); limits under `same_problem` in `config/<domain>/domain.yaml`; tests `tests/same`, `voice_integration/tests/test_same_problem.py`
- Demo (needs `OFFICER_PASSWORD` set to that password): `backend/.venv/Scripts/python scripts/demo.py --scenario {1,2,3,4} [--base-url http://localhost:8000] [--accelerate 21600]` (server running with `DEMO_MODE=true` for scenarios 2-4; scenario 3 moves the demo clock `--accelerate` simulated seconds per watchdog tick)
- Start/stop a local server: `powershell -File scripts/start_server.ps1 [-Port 8000] [-Db data/demo_live.db]` · `powershell -File scripts/stop_server.ps1 [-Port 8000]` (log in `.superpowers/server-<port>.log`)
- FCAW calibration: `backend/.venv/Scripts/python scripts/calibrate_fcaw.py --domain district` (writes `config/fcaw_profiles.calibrated.yaml`, live only with `FCAW_PROFILE_PATH`, and `docs/metrics/calibration.md`)
- Delay model metrics: `backend/.venv/Scripts/python scripts/train_delay.py --domain district` (writes `docs/metrics/delay.json`)
- Auditor calibration: `backend/.venv/Scripts/python scripts/calibrate_auditor.py --domain district` (writes `config/district/auditor_calibration.json`, `docs/metrics/routing_district.json`)
- SLA watchdog: background thread with `WATCHDOG_ENABLED=true` (interval `watchdog.interval_s` in `config/<domain>/domain.yaml`); one pass on demand: `POST /api/admin/watchdog/tick` (`advance_hours` only in DEMO_MODE)
- Status report: refresh `docs/STATUS.md` at every phase gate
- Frontend: `cd frontend && npm install && npm run dev` (:5173; `VITE_API_BASE` defaults to http://127.0.0.1:8000) · tests `npm test -- --run`
