# CLAUDE.md: project rules (HackFusion 4.0 grievance redressal)

Agentic grievance redressal system. Full spec: `START_PROMPT.md` and `docs/HackFusion_USP_Blueprint_v2.pdf`. Plan of record: `docs/plan.md`.

## Hard rules (never break, enforce in code + tests)
1. Sensitive cases (`sensitive=True` in the Category Master) are never auto-closed. Enforced by the deterministic policy engine, not by prompts.
2. `sensitive` and `identity_hiding` come from the Category Master CSV. No hard-coded category lists.
3. AI never rejects a grievance or decides legal liability.
4. Duplicates are suggestions. Link to an incident only after human approval. Never merge or delete grievance records; each keeps its own ID, history and notifications.
5. Every AI action is logged in the hash-chained ledger as `AI_SYSTEM` (model, confidence, timestamp, reasoning summary, tool, record, policy rule, decision). Human actions as `HUMAN`.
6. No PII, exact GPS or raw attachments in Langfuse, logs or public dashboards. Redaction runs in the Langfuse `mask` function; if redaction fails, drop the trace. Log decision summaries, never chain-of-thought or raw prompts.
7. Scores, summaries, image checks and officer reliability are recommendations; label them so.
8. AI never transfers cases or penalises officers by itself; reassignment needs jurisdiction + qualification match and supervisor approval where configured.
9. Never contact placeholder emails/webhooks. Notifications go through mock channels or n8n test webhooks.
10. Priority = severity + urgency + distinct affected citizens, not raw submission count.
11. The CSVs are the source of truth; evaluation uses unseen data, so all domain logic is config-driven (`config/district`, `config/college`).
12. On LLM failure or low confidence, fall back to human review, never to an automatic action.

## Process
- Superpowers for process: brainstorming (only for open decisions) → writing-plans → TDD → verification-before-completion → requesting-code-review.
- ECC for specialist checks: `/code-review`, `/security-scan`, `/build-fix`, Python/TypeScript rules.
- Stop at the end of each phase: show test output, commit, wait for approval.

## Stack
Python 3.11 · FastAPI · SQLModel/SQLite · LangGraph · Langfuse · sentence-transformers + FAISS · h3 · lifelines · scikit-learn · networkx · Presidio · hashlib/hmac/imagehash · APScheduler · n8n · React + Vite + TS + Tailwind + Leaflet · pytest/vitest.

## Voice
Reference repo: `C:\Users\DANISH JAIN\Downloads\Multilingual-Voice-Transcriber-and-Translator-main`. Reuse the STT → translate → TTS pipeline idea in `backend/app/voice/` behind provider interfaces. Do not copy the PyQt5 GUI. Languages: mr, hi, en.

## Commands (keep updated)
- Backend: `cd backend && uvicorn app.main:app --reload`
- Tests: `cd backend && pytest -q`
- Seed: `python scripts/seed.py --domain district`
- Demo: `python scripts/demo.py`
- Frontend: `cd frontend && npm run dev`
