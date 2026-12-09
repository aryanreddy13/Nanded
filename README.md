# Nyaya Setu

Agentic, multilingual (`mr` / `hi` / `en`) grievance redressal system for **HackFusion 4.0** that turns a submit-and-wait portal into a proactive, auditable multi-agent system, runnable unchanged on both **district** and **college** domain configs.

## Setup (5 Commands, Windows)

```powershell
cd backend; py -3.11 -m venv .venv; .venv\Scripts\python -m pip install -r requirements-core.txt
.venv\Scripts\python -m pip install gTTS SpeechRecognition translate   # optional voice providers
cd ..\frontend; npm install
cd ..\backend; .venv\Scripts\uvicorn app.main:app --reload        # API :8000 (auto-seeds SQLite + BM25 index)
cd ..\frontend; npm run dev                                        # UI  :5173 (/citizen, /admin)
```

> **Docker:** `docker compose up -d` starts `api` (`:8000`) and `n8n` (`:5678`).  
> **Tests (hermetic, no network):** `cd backend && .venv\Scripts\python -m pytest -q` · `cd frontend && npm test -- --run`

## Architecture

```mermaid
flowchart LR
  C["Citizen (Text / Voice WAV / Missed-Call IVR)"] --> STT["Voice STT (mr-IN/hi-IN/en-IN)"]
  STT --> R1["PII Redaction (Presidio/Regex + Verhoeff)"]
  C --> R1
  R1 --> IN["Intake Agent + Loop Guard + Emergency 108/112"]
  IN -->|"Citizen Confirmation Gate"| PG["Policy Guard + Shield Mode"]
  PG -->|"Sensitive (RULE-1)"| HR["Human Review Queue"]
  PG -->|"Standard"| CM["Case Memory (BM25 / Embeddings)"]
  CM --> RT["FCAW Router (Priority + Jurisdiction/Load)"]
  RT --> DUP["Duplicate Narrowing (H3 + FCAW) & Judge"]
  DUP --> AUD["Auditor (LLM + Conformal Calibration)"]
  AUD -->|"Low Conf / LLM Error (RULE-12)"| HR
  AUD -->|"Allow"| AS["Assigned -> Watchdog -> Closure Verification"]
  PG & CM & RT & DUP & AUD & AS --> LD["Hash-Chained Audit Ledger (SHA-256)"]
  PG & CM & RT & DUP & AUD & AS --> LF["Langfuse Tracing (Fail-Closed Mask)"]
```

## API & Voice Docs
- Full REST API reference: [`docs/API.md`](docs/API.md)
- Voice pipeline, WAV format, and local privacy alternatives: [`docs/VOICE.md`](docs/VOICE.md) (default `GoogleSTT` / `gTTS` / `translate` send audio/text to Google/MyMemory; `WhisperSTT` and Groq `english_text` keep processing local/in-pipeline).

## Hard Rules Enforcement (`AGENTS.md` / `CLAUDE.md`)

| Rule | Guarantee | Enforcement (`file:function`) |
|---|---|---|
| 1 | Sensitive cases never auto-closed | `backend/app/core/policy/engine.py:evaluate` (`RULE-1`), `shield.py:apply_shield`, `agents/graph.py:policy_guard` |
| 2 | Flags from Category Master CSV only | `backend/app/domain/loader.py:load_domain`, `engine.py` (no hard-coded IDs) |
| 3 | AI never rejects or decides liability | `backend/app/core/policy/engine.py:evaluate` (`RULE-3`), `db/models.py:GrievanceStatus` (no `REJECTED`) |
| 4 | Duplicates suggest only; never merge/delete | `backend/app/core/policy/engine.py:evaluate` (`RULE-4`), `core/incidents.py:link_incident` |
| 5 | Every AI/Human action in hash-chained ledger | `backend/app/ledger/chain.py:append`, `agents/logging.py:log_ai`, `api/human.py:log_human` |
| 6 | No PII/GPS/raw media in Langfuse or public | `backend/app/privacy/redact.py:redact`, `mask.py:langfuse_mask`, `observability/tracing.py:span` |
| 7 | Scores/summaries labelled `recommendation` | `backend/app/core/fcaw/scorer.py:FCAWResult`, `auditor.py:AuditResult`, `insights/why.py:why_card` |
| 8 | AI never transfers/penalises; reassign checks | `backend/app/core/policy/engine.py:evaluate` (`RULE-8`), `core/lifecycle.py:assignment_problem` |
| 9 | No placeholder contacts dialled | `backend/app/notify/channels.py:Notifier.send`, `api/catalog.py:departments` |
| 10 | Priority uses distinct citizens, not raw count | `backend/app/core/routing.py:priority_signals`, `core/incidents.py` |
| 11 | Config-driven (`district` & `college`) | `backend/app/domain/loader.py:load_domain`, `config/district/`, `config/college/` |
| 12 | LLM failure / low confidence → human review | `backend/app/core/policy/engine.py:evaluate` (`RULE-12`), `agents/graph.py`, `api/grievances.py` |

## Evaluation Metrics (`docs/metrics/`)

| Metric | Measured Result | Honest Synthetic-Data Note |
|---|---|---|
| **Routing (leave-one-out)** | **1.00** (`routing_district.json`) | Auditor conformal calibration applied (909 correct / 12 wrong routes). |
| **Duplicates (120-item test set)** | Auto band: **P=0.831 / R=0.983**; +Judge band: **P=0.638 / R=1.00** (`duplicates.json`) | BM25 over `english_text`; false positives are deliberate same-locality near-misses. |
| **Delay survival (KM holdout)** | Mean C-index **0.542** (`delay.json`, 800 cases, 304 censored) | Synthetic history has limited learnable signal; blended with FCAW `delay_risk`. |
| **FCAW calibration (30% holdout)** | `delay_risk` AUC 0.633→0.633 (Brier 0.538→0.377); `duplicate` AUC 0.991→0.989 (`calibration.md`) | `closure_risk` (AUC 0.453→0.473) rejected by guard (< 0.55); illustrative weights kept. |

## Langfuse Observability (Scenarios 1–4)
Public masked traces from the live Groq run (`LANGFUSE_PUBLIC_TRACES=true`, all PII/GPS stripped by `langfuse_mask`):
- **Scenario 1 (`NS-000001`):** https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614
- **Scenario 2 (`NS-000002`, Shield Mode):** https://cloud.langfuse.com/trace/45b6182f434c0f4779f08aa861e70c80
- **Scenario 3 (`NS-000003` / `NS-000004`, Duplicate + Watchdog):** https://cloud.langfuse.com/trace/8f25ea8732f81b6ad1f36a3eb3ccf445 · https://cloud.langfuse.com/trace/a412f3d472b94684b2109b2a983ebd56
- **Scenario 4 (`NS-000005`, Closure Dispute):** https://cloud.langfuse.com/trace/267b8ebf84a62a103e4c9098aec0d2a4

> One-command demo reset & launch (fresh DB + seed + BM25 index + backend + frontend): `powershell -File scripts/reset_demo.ps1`

## Known Limitations
- **Synthetic data:** Officer roster, locality coordinates, and college history are synthetic (`synthetic=True`).
- **Demo authentication:** Human endpoints use the `X-User-Id` header for audit attribution; production deployment requires SSO/JWT.
- **Mock notifications:** Outbound alerts write to `OutboxMessage` or local n8n test webhooks (`http://localhost:5678/webhook-test`).
- **Default voice endpoints:** `GoogleSTT`, `gTTS`, and `translate` call external APIs; swap via `VOICE_STT=whisper` / `VOICE_TRANSLATE=llm` for air-gapped privacy.
