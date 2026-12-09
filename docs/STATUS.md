# Repository Status (`docs/STATUS.md`)

Refreshed: 2026-12-10 · Branch: `phase-4-reach` · Spec: `AGENTS.md`, `START_PROMPT.md`, `docs/plan.md`.

## 1. Phase Status vs `docs/plan.md`

| Phase | Status | Highlights |
|---|---|---|
| **Phase 0: Foundation** | **DONE** | Domain loader, CSV seed (30/800/20), hash-chained ledger, PII redaction + Verhoeff, fail-closed Langfuse mask, Docker |
| **Phase 1: Core Flow** | **DONE** | Groq/Gemini/OpenAI/Fake LLM, deterministic policy engine (`RULE-1..12`), Shield Mode, BM25 Case Memory, FCAW router, conformal auditor, LangGraph pipeline, Citizen/Admin UI, Scenarios 1–2 |
| **Phase 2: Duplicates + Delays** | **DONE** | H3 narrowing + fingerprints, FCAW duplicate scoring + judge band, human-linked incidents, KM survival delay model, SLA watchdog + demo clock, cadence + n8n, alerts/bottlenecks, Scenario 3 |
| **Phase 3: Decision Core** | **DONE** | Shared signal cache, logistic FCAW calibration + guard, SHA-256/dHash evidence reuse, closure verification, Bayesian officer reliability, confirm/dispute/reopen, FCAW bars, Scenario 4 |
| **Phase 4: Reach + Depth** | **DONE** | `backend/app/voice/` (16 kHz browser WAV + ffmpeg fallback, `mr-IN`/`hi-IN`/`en-IN`, Groq `english_text` primary, gTTS), missed-call IVR, `college` domain (15 cats/12 depts) + live switch, H3/Leaflet GIS hotspot map, Why card + officer copilot, networkx Grievance Graph + brief, Silent Zone Radar, Time-lapse replay, bottlenecks demo-clock fix, intake loop guard + out-of-jurisdiction + emergency 108/112 banner |
| **Phase 5: Polish** | **DONE** | `README.md` (5-cmd setup, Mermaid architecture, rules map, metrics table, limitations), `docs/VOICE.md`, `docs/DEMO_SCRIPT.md`, `docs/STATUS.md` |

## 2. Verification Results
- **Backend (`pytest -q`):** **484 passed, 2 skipped** (76.31s).
- **Frontend (`npm test -- --run` + `tsc --noEmit`):** **12 test files, 16 tests passed**; TypeScript clean.
- **Live Marathi Voice Check:** `POST /api/intake/draft` with Marathi WAV -> `GoogleSTT` (`mr-IN`) -> Groq `C001` (`Loha`, `english_text`) -> `gTTS` MP3 (`81408` b64 chars), HTTP 200.

## 3. Active Config & Stack
- `.env` keys: `APP_NAME`, `DOMAIN`, `DATABASE_URL`, `LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-120b`, `GROQ_API_KEY`, `HMAC_SECRET`, `LANGFUSE_*`, `N8N_WEBHOOK_BASE`, `EMBEDDER=bm25`, `DEMO_MODE`, `LANGFUSE_PUBLIC_TRACES`.
- Voice packages (`gTTS`, `SpeechRecognition`, `translate`) installed in `backend/.venv`.

## 4. Known Limitations
- Synthetic coordinates, officer roster, and college history (`synthetic=True`).
- Demo auth via `X-User-Id`; mock notification channels / local n8n test webhooks.
- `closure_risk` calibration rejected by AUC guard (< 0.55) on synthetic proxy labels; illustrative weights retained.
