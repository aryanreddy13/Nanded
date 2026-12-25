# Nyaya Setu

An agentic, multilingual (`mr` / `hi` / `en`) grievance redressal system for **HackFusion 4.0** that turns a submit-and-wait portal into a proactive, auditable multi-agent system.
Every AI suggestion is checked by a deterministic policy engine, logged to a tamper-evident SHA-256 hash-chained ledger, and traced with fail-closed PII redaction.
Runs unchanged on both **district** (Nanded, 30 categories / 20 departments) and **college** (15 categories / 12 departments) domain configurations.

> **Demo Video:** `[Demo video link placeholder — 3–5 min walkthrough]` · **Demo Script:** [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md)

## Setup (6 Commands, Windows)

```powershell
copy .env.example .env                                               # set HMAC_SECRET (non-default) and GROQ_API_KEY
cd backend; py -3.11 -m venv .venv; .venv\Scripts\python -m pip install -r requirements-core.txt
.venv\Scripts\python -m app.set_password --all                      # still in backend: officer login password (asks for it)
cd ..\frontend; npm install
cd ..\backend; .venv\Scripts\uvicorn app.main:app --reload        # API :8000 (auto-seeds SQLite + BM25 index)
cd ..\frontend; npm run dev                                        # UI  :5173 (/citizen, /track, /call, /admin)
```

> **One-command demo reset & launch:** `powershell -File scripts/reset_demo.ps1`  
> **Optional server voice providers (for non-Chrome WAV fallback):** `backend\.venv\Scripts\python -m pip install gTTS SpeechRecognition translate` (default STT uses `GroqWhisperSTT` `whisper-large-v3-turbo` with `GoogleSTT` fallback; see [`docs/VOICE.md`](docs/VOICE.md)).  
> **Photo checks (optional, ~1 GB):** `backend\.venv\Scripts\python -m pip install -r backend\requirements-vision.txt`, then `backend\.venv\Scripts\python scripts\get_vision_model.py`, then set `VISION_PROVIDER=siglip` in `.env`. Runs on this machine; not included in the Docker image. See [`models/vision/README.md`](models/vision/README.md).  
> **Docker:** `docker compose up -d` starts `api` (`:8000`) and `n8n` (`:5678`). Then set officer logins: `docker compose exec api python -m app.set_password --all`.  
> **n8n notifications:** import the workflows once with `docker compose exec n8n n8n import:workflow --separate --input=/home/node/workflows`. Set `N8N_ENABLED=true` when the API runs outside Docker (Compose sets it). If you imported them before 25 Dec 2026, delete those copies in n8n and import again (the old files listened at the wrong address). Test webhooks accept one call each time you press *Listen for test event* in the n8n editor; messages n8n does not accept stay in the outbox with `delivered=false`.  
> **Tests (hermetic, no network):** `cd backend && .venv\Scripts\python -m pytest -q` · `cd frontend && npm test -- --run`

## Architecture

```mermaid
flowchart LR
  C["Citizen (Text / Voice / Missed-Call IVR)"] --> STT["Web Speech / GroqWhisperSTT + GoogleSTT"]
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

## Features Mapped to PS Capabilities & USPs

| PS Capability / USP | Implementation |
|---|---|
| **Multilingual Voice + Text Intake** | `mr` / `hi` / `en` chat, Web Speech live transcript + lazy `/api/tts`, `GroqWhisperSTT` (`whisper-large-v3-turbo`) + `GoogleSTT` WAV fallback, missed-call IVR (`/api/ivr/missed-call`), emergency help: 108/112 call buttons, an email alert to the configured ambulance and police addresses, and queue pinning. The phone's location gives the taluka, and a language change applies to the whole conversation |
| **FCAW Decision Core** | Config-driven weighted profiles (`config/fcaw_profiles.yaml`) for priority, duplicate scoring, delay risk, and closure risk with missing-signal renormalisation and logistic calibration guard |
| **Shield Mode & Policy Guard** | Deterministic `RULE-1..12` engine (`app/core/policy/engine.py`), one-time private case token, text/GPS hidden from the public and from other officers (supervisors see everything), `403` on AI close/reject attempts |
| **Duplicate Narrowing & Incidents** | H3 spatial cell + fingerprint narrowing, FCAW duplicate scoring + LLM judge band, human-approved linking to `Incident` (`RULE-4`: never merges or deletes records) |
| **SLA Watchdog & Delay Survival** | Numpy Kaplan-Meier survival ETA (`DelayModel`), demo-clock-driven escalation cadence (`Critical`/`High`/`Medium`/`Low`), reminders, and n8n webhook dispatch |
| **Risk-Based Closure & Evidence Integrity** | SHA-256 / dHash image reuse check, geo/time mismatch flags, human verification for high-risk closures, citizen confirm/dispute reopen |
| **Photo Checks** (optional) | Teammate's SigLIP classifier, run locally with faces blurred: a citizen's photo suggests a category (photo kept for the officer, without its GPS details), and an "after" photo that still shows the reported problem sends the closure to a senior officer |
| **Hash-Chained Ledger & Insights** | Tamper-evident `AI_SYSTEM` / `HUMAN` SHA-256 chain (`GET /api/audit-logs/verify`), Leaflet H3 hotspot map (centroids only), networkx Grievance Graph + brief, Silent Zone Radar, Time-lapse replay |
| **Live Domain Switch** | Switch between `district` and `college` configs via sidebar `District | College` toggle or `POST /api/admin/config/switch` |

## Citizen App (Expo Go)
The app in `mobile/` has the same three citizen screens (register, track, missed call). The phone and the computer must be on the same Wi-Fi.
1. Backend, reachable from the phone: `cd backend && .venv/Scripts/uvicorn app.main:app --host 0.0.0.0`
2. App: `cd mobile && npm install && npx expo start`
3. Open Expo Go and scan the QR code.

The app looks for the server on port 8000 of the computer it is loaded from; set `EXPO_PUBLIC_API_BASE` to use another. Tests: `npm test`.

## API & Voice Docs
- Full REST API reference: [`docs/API.md`](docs/API.md)
- Voice pipeline, WAV format, and local privacy alternatives: [`docs/VOICE.md`](docs/VOICE.md)

## Hard Rules Enforcement (`AGENTS.md` / `CLAUDE.md`)

| Rule | Guarantee | Enforcement (`file:function`) |
|---|---|---|
| 1 | Sensitive cases never auto-closed | `backend/app/core/policy/engine.py:evaluate` (`RULE-1`), `shield.py:apply_shield`, `agents/graph.py:policy_guard` |
| 2 | Flags from Category Master CSV only | `backend/app/domain/loader.py:load_domain`, `engine.py` (no hard-coded IDs) |
| 3 | AI never rejects or decides liability | `backend/app/core/policy/engine.py:evaluate` (`RULE-3`), `db/models.py:GrievanceStatus` (no `REJECTED`) |
| 4 | Duplicates suggest only; never merge/delete | `backend/app/core/policy/engine.py:evaluate` (`RULE-4`), `core/incidents.py:link` |
| 5 | Every AI/Human action in hash-chained ledger | `backend/app/ledger/chain.py:append`, `agents/logging.py:log_ai`, `api/human.py:log_human` |
| 6 | No PII/GPS/raw media in Langfuse or public | `backend/app/privacy/redact.py:redact`, `mask.py:langfuse_mask`, `observability/tracing.py:span` |
| 7 | Scores/summaries labelled `recommendation` | `backend/app/core/fcaw/scorer.py:FCAWResult`, `auditor.py:AuditResult`, `insights/why.py:why_card` |
| 8 | AI never transfers/penalises; reassign checks | `backend/app/core/policy/engine.py:evaluate` (`RULE-8`), `core/lifecycle.py:assignment_problem` |
| 9 | No placeholder contacts dialled | `backend/app/notify/channels.py:Notifier.send`, `api/catalog.py:departments` |
| 10 | Priority uses distinct citizens, not raw count | `backend/app/core/routing.py:priority_signals`, `core/incidents.py:refresh_priority` |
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

## Known Limitations
- **Synthetic data:** Officer roster, locality coordinates, and college history are synthetic (`synthetic=True`).
- **Officer accounts:** Officers log in with a password (salted scrypt hash) and an 8-hour signed token. `--all` gives every officer the same password, which is for demos only; use `--officer <ID>` for individual ones. There is no SSO, self-service reset or per-department data restriction yet.
- **Public tracking:** Anyone with a grievance ID can see its status and redacted description (hidden for sensitive cases).
- **Places:** citizens can name any of Maharashtra's 358 talukas, or Mumbai (`data/district/maharashtra_talukas.csv`, from the Marathi and English Wikipedia lists). The demo has officers for Nanded only, so a case from elsewhere goes to a supervisor, who chooses the officer in Review or in the case.
- **Category check:** the assistant always makes its best guess, allowing for misheard speech. Below `min_confidence` it asks "Is your complaint about this?"; above it, it says what it understood and the citizen can change it. Yes/no words are in `config/intake_rules.yaml`.
- **Complaint photos:** take one with the camera or choose one from the device (shown when `VISION_PROVIDER=siglip`). The photo suggests a category and is shown to logged-in officers with the case. Its hidden GPS details are removed. Photos of confidential complaints are not run through the photo model; only the assigned officer and supervisors can see them.
- **Case updates:** each status change records a WhatsApp message to the citizen in their language and a JSON work order, escalation or closure call to the department's `MOCK-WEBHOOK-*` address (`backend/app/notify/updates.py`). Both are outbox records and are never sent.
- **Recurrence alert:** `min_cases` separate cases of one problem in one taluka within `window_days` raise an alert (`recurrence` in `config/<domain>/domain.yaml`).
- **Mock notifications:** Outbound alerts write to `OutboxMessage` or local n8n test webhooks (`http://localhost:5678/webhook-test`, with `N8N_ENABLED=true`). No real SMS, call or email is sent, except emergency alerts when `RESEND_API_KEY` is set.
- **Emergency alerts:** these are emails to the addresses in `.env`, not a connection to the real 108 or 112 services, so the call buttons are always shown. The alert contains the citizen's words, and the location, name and phone when known. None of these is stored or logged by the alert. A missed call gives no location.
- **Officer sound:** the browser plays the new-task beep only while the console is open, and after one click on the page.

## Roadmap
- SSO for officers and department-scoped access to cases.
- Live telephony / SIP trunking adapter for missed-call IVR and WhatsApp Business API webhook integration.
- Optional on-device `WhisperSTT` + `multilingual-e5-small` deployment profile for air-gapped environments.

## Team
Built for **HackFusion 4.0** by the **Nyaya Setu** team.
