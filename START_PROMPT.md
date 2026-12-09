# Build prompt: Nyaya Setu (HackFusion 4.0, Agentic AI Track)

You are the lead engineer building our HackFusion 4.0 entry: an agentic AI grievance redressal system that turns a submit-and-wait portal into a proactive, multi-agent system. Build it end to end, phase by phase, following the process and specs below. Read `CLAUDE.md` first; its rules override anything else.

(Project name "Nyaya Setu" is a placeholder; keep it in one config value so we can rename.)

---

## 0. How to work (skills and process)

Use skills; do not improvise process.

**Process (Superpowers):**
1. `superpowers:brainstorming`: only to confirm open decisions in section 9. Keep it short; the design is already decided in this prompt.
2. `superpowers:writing-plans`: write `docs/plan.md` from this prompt, split into the phases in section 7. This plan is the single plan of record (do not create a second plan with ECC's planner).
3. `superpowers:using-git-worktrees` if useful, then `superpowers:subagent-driven-development` (or `superpowers:executing-plans`) to implement.
4. `superpowers:test-driven-development` for every module with logic (policy gate, FCAW, ledger, redaction, duplicates, watchdog, closure risk).
5. `superpowers:systematic-debugging` for any failing test or bug.
6. `superpowers:verification-before-completion` before saying any phase is done: run the tests and show the output.
7. `superpowers:requesting-code-review` at the end of each phase.

**Specialist tools (ECC, installed as the `ecc@ecc` plugin; source also at `C:\Users\DANISH JAIN\Downloads\ECC-main`):**
- `/code-review` for a fresh-context review at the end of each phase.
- `/security-scan` (AgentShield) after Phase 0 and before submission.
- `/build-fix` when builds or dependencies break.
- Use ECC's Python and TypeScript rules/skills for code style, FastAPI patterns, testing and security review.
- Do not run ECC's planning flow in parallel with Superpowers' plan.

**Voice reference repo:** `C:\Users\DANISH JAIN\Downloads\Multilingual-Voice-Transcriber-and-Translator-main`
- Read `main.py` and `language_codes.json` to reuse the pipeline idea: record → speech-to-text → translate → text-to-speech.
- Do **not** copy the PyQt5 GUI. Rebuild the pipeline as a backend service (`backend/voice/`) behind a provider interface:
  - `SpeechToText`: default `speech_recognition` (Google, as in the repo) for the prototype; pluggable `whisper` / AI4Bharat IndicConformer provider.
  - `Translator`: default the repo's `translate` library; pluggable LLM / IndicTrans2 provider.
  - `TextToSpeech`: gTTS (as in the repo); pluggable Indic-TTS provider.
- Languages: Marathi (`mr`), Hindi (`hi`), English (`en`). Add the codes from `language_codes.json`.
- Mark in the README that the default providers send audio to Google endpoints, and that the pluggable providers can run locally for privacy.

**Checkpoints:** stop at the end of every phase, show test results and a short demo script, commit with a clear message, and wait for my go-ahead before the next phase.

---

## 1. Inputs

Copy these into the repo:
- `data/district/grievance_category_master.csv` (30 categories, policy source of truth)
- `data/district/mock_grievance_history.csv` (800 synthetic cases)
- `data/district/department_directory.csv` (20 departments)
- `docs/HackFusion_USP_Blueprint_v2.pdf` (our design blueprint), `docs/dataset_guide.pdf` (organisers' guide)

Facts about the data:
- Join keys: `history.category_id → category_master.category_id`, `history.department_id → department_directory.department_id`, `category_master.responsible_department_id → department_directory.department_id`. Keep IDs unchanged.
- **The CSV is the source of truth.** The website preview names some departments differently (e.g., D018); ignore the preview.
- Data has no officer IDs, GPS, evidence files or Marathi/Hindi text. Create: `data/district/officer_roster.csv` (synthetic, 3–5 officers per department with jurisdiction talukas, qualifications, max_load), `data/district/locality_coords.csv` (approximate lat/lon per locality, marked synthetic), and `data/test/multilingual_complaints.json` (60+ Marathi/Hindi/English complaints including paraphrased duplicates).
- Evaluation uses **fresh, unseen data**. Nothing may be hard-coded to these rows; everything is read from config.

---

## 2. Non-negotiable rules (also in CLAUDE.md)

1. Sensitive cases (`sensitive=True` in the Category Master) are **never** auto-closed. Enforced in deterministic code, not prompts.
2. Read `sensitive` and `identity_hiding` from the CSV. Never hard-code a category list.
3. AI must not reject a grievance or determine legal liability.
4. Duplicates are **suggested**, then linked only after human approval. Never merge or delete; every grievance keeps its own ID, status history and notifications.
5. Every AI action is logged as an `AI_SYSTEM` actor entry: `{actor, model, confidence, timestamp, reasoning_summary, tool, record_id, policy_rule, decision}`. Human actions are logged as `HUMAN` with the user ID.
6. No PII, exact GPS or raw attachments in Langfuse or any public dashboard. Log decision summaries, not private chain-of-thought or raw prompts.
7. Risk scores, AI summaries, image checks and officer reliability are **recommendations**, labelled as such in UI and API.
8. AI never transfers cases or penalises officers by itself. Reassignment respects jurisdiction + qualification and needs supervisor approval where configured.
9. Placeholder emails and webhook IDs are never contacted. All notifications go through mock channels / n8n test webhooks.
10. Priority reflects severity, urgency and affected population (distinct citizens), not raw submission count.

---

## 3. Architecture and stack

- **Backend:** Python 3.11, FastAPI, SQLModel + SQLite (Postgres-ready), Pydantic v2, APScheduler for scheduled jobs.
- **Agents:** LangGraph supervisor graph. LLM behind a provider interface (`LLM_PROVIDER` env: openai / gemini / groq). All LLM outputs are structured (Pydantic schemas).
- **Observability:** Langfuse Python SDK, one span per agent node; a `mask` function applies PII redaction to every payload, and if redaction fails the trace is dropped (fail closed).
- **Retrieval:** sentence-transformers multilingual model (`sentence-transformers/LaBSE` or `intfloat/multilingual-e5-small`) + FAISS (or Chroma).
- **Analytics:** `h3`, `lifelines` (survival model), `scikit-learn` (calibration / logistic weights), `networkx` (Grievance Graph).
- **Privacy:** Microsoft Presidio + custom Indian recognizers (phone `(\+91)?[6-9]\d{9}`, Aadhaar 12-digit with Verhoeff check, PIN code, vehicle number), applied to the original text and its English translation.
- **Integrity:** SHA-256 (`hashlib`), HMAC-SHA256 (`hmac`), perceptual hash (`imagehash`).
- **Notifications:** n8n webhooks (local docker) with mock email / WhatsApp / SMS / IVR channels; a `MockChannel` fallback that writes to an outbox table.
- **Frontend:** React + Vite + TypeScript + Tailwind. Two apps (or two routes): Citizen Portal and Officer/Admin Console. Leaflet for the GIS map.
- **Tests:** pytest (backend), vitest (frontend). Seed script + demo script.

### Repository layout
```
backend/
  app/main.py              # FastAPI app
  app/config.py            # loads settings + domain config (district | college)
  app/db/                  # models, session, seed from CSV
  app/api/                 # routers (section 4)
  app/ledger/              # hash-chained audit ledger
  app/privacy/             # PII redaction, Langfuse mask, HMAC identities
  app/agents/              # LangGraph graph + agent nodes
  app/core/fcaw/           # FCAW Decision Core (profiles, scoring, calibration, tiers)
  app/core/graph/          # Grievance Graph
  app/core/models/         # delay (survival), duplicate scoring, closure risk, reliability
  app/voice/               # STT / translate / TTS providers (from the reference repo)
  app/notify/              # channels, cadence policy, n8n client
  app/jobs/                # watchdog scheduler, nightly analytics
  tests/
frontend/
  citizen/ admin/ (or src/routes/...)
config/
  district/  college/      # domain configs: category master, departments, roster, escalation chain, locations
data/  docs/  scripts/  n8n/
CLAUDE.md  README.md  docker-compose.yml  .env.example
```

---

## 4. Mock API (minimum)

```
GET    /api/categories                 GET  /api/departments
GET    /api/grievances/history?q=      POST /api/grievances            (from a confirmed draft)
GET    /api/grievances/{id}            PATCH /api/grievances/{id}/assign
PATCH  /api/grievances/{id}/status     POST /api/grievances/{id}/closure-report
POST   /api/grievances/{id}/dispute    POST /api/grievances/{id}/confirm
POST   /api/intake/draft               (text or audio → structured draft)
POST   /api/work-orders                GET  /api/audit-logs  /api/audit-logs/verify
GET    /api/review-queue               POST /api/review/{item_id}/decision   (approve | reject | request_info)
GET    /api/incidents                  GET  /api/alerts       GET /api/insights/*
POST   /api/admin/config/switch?domain=college|district
```
Write the API README (`docs/API.md`) as you go.

---

## 5. Components to build

### 5.1 Intake agent
- Text or voice in mr / hi / en. Voice goes through `app/voice` STT, with the language detected or chosen.
- Produces a structured draft: `category_suggestion, description, location (taluka/locality or campus/block), urgency, missing_details[]`. Asks follow-up questions until required fields are filled.
- **Citizen confirmation gate:** nothing is submitted until the citizen confirms the draft. Replies go in the citizen's language (text, and TTS voice note if voice was used).
- Missed-call flow (simulated): `POST /api/ivr/missed-call` → callback session → same intake via voice.

### 5.2 Policy Guard
- Looks up the Category Master. Applies `sensitive`, `identity_hiding`, `auto_resolution_allowed`, `sla_days`, `default_priority`.
- **Shield Mode** for sensitive cases: redact PII before any LLM call, route only to the responsible protected department, issue a random case token (store only its SHA-256 hash), lock to human review, Critical contact tier.
- Pure-code rules engine with unit tests, including a test that an LLM output requesting closure of a sensitive case is rejected (jailbreak test).

### 5.3 Case Memory (RAG)
- Embed history `complaint_text`; top-k (k=5) similar cases with IDs, department, resolution time, outcome. Evidence only; never overrides policy.

### 5.4 FCAW Decision Core (`app/core/fcaw/`)
Function-Centric Adaptive Weighting: each function scores normalised signals (0–1) with its own weights.
`S_f = Σ w_f,i · x_i`, with `Σ w_f,i = 1`.

Starting profiles (YAML in `config/fcaw_profiles.yaml`, labelled illustrative):
| Function | Signals (weight) |
|---|---|
| duplicate | semantic 0.45, geo 0.35, time 0.20 |
| priority | severity 0.35, affected_citizens 0.30, vulnerable_site 0.20, days_open 0.15 |
| delay_risk | dept_delay_history 0.30, current_workload 0.25, complexity 0.20, sla_remaining 0.15, similar_cases 0.10 |
| closure_risk | evidence_match 0.30, citizen_signal 0.25, geo_time_consistency 0.15, officer_reliability 0.15, closure_speed_vs_norm 0.15 |
| routing_confidence | classifier_conf, auditor_agreement, precedent_agreement (equal) |
| root_cause | affected_citizens, recurrence, severity, departments_involved (equal) |

- Output for every score: `{function, signals, weights, contributions, score, tier, policy_overrides, explanation}`. Show contributions in Langfuse and the admin UI.
- Tiers: Low < 0.35 ≤ Medium < 0.6 ≤ High < 0.8 ≤ Critical (configurable).
- **Hard policy overrides sit above scores** (e.g., sensitive → always human review).
- Calibration script `scripts/calibrate_fcaw.py`: fits weights per function with logistic regression where labels exist (delay: SLA breach in history; closure: reopen / "Not satisfied" proxy; duplicate: labelled pairs from the test set + reviewer decisions). Weights stay normalised; write calibrated profiles to a new file and report before/after metrics.
- Signals are computed once per case and reused by every function (shared signal cache).

### 5.5 Duplicate Suggestion + Incident Graph
- Step 1, narrow: same department (not exact category), same H3 cell + neighbours (or same locality when there is no GPS), category-sized time window + the previous window.
- Step 2, score with the FCAW duplicate profile (multilingual embeddings, so mr/hi/en match each other).
- Step 3, decide: ≥ 0.75 → suggestion to the review queue; 0.60–0.75 → LLM judge, then review queue; < 0.60 → new incident.
- Reviewer: confirm / reject / request info. Only on confirm → link to an `incident_id`. Every decision is a `HUMAN` ledger entry and a training label.
- Never merge sensitive cases; matches between them only raise a pattern alert to the protected department.
- SHA-256 metadata fingerprints: `same_person = sha256(hmac_phone | category | cell | window)` detects resubmission (reply with the existing ID); `same_issue = sha256(category | cell | window)` is a fast pre-filter. Phone numbers stored only as HMAC-SHA256.
- **Grievance Graph (networkx):** nodes complaint, incident, location, asset (inferred), department, officer. Gives: distinct affected citizens per incident/root cause, recurrence, department confusion edges. Root-cause criticality ranking + generated one-page "permanent fix" brief citing case IDs.

### 5.6 Router + Auditor
- Router: department from Category Master; officer from roster by jurisdiction + qualification + load; priority via the FCAW priority profile; due date = submission + sla_days.
- Auditor: independent second pass (category, department, priority, sensitivity). Calibrated confidence (conformal, from history). Disagreement or low confidence → review queue with the reason.

### 5.7 Deadline Watchdog (`app/jobs/watchdog.py`)
- Delay model: survival model (`lifelines`, includes open cases as censored) + FCAW delay_risk → expected resolution, ETA range, P(miss).
- Checkpoints (shift earlier as P(miss) rises): 50% SLA reminder; 75% SLA workload check → reassignment suggestion (supervisor approves); before breach → escalation to the next level in the configured escalation chain with deadline status + reminder history.
- A credible progress update from the officer within SLA pauses further nudges.
- **Risk-tiered contact cadence** (config): Critical = IVR call every 30 min + SMS to supervisor, until acknowledged; High = call/WhatsApp every 2 h in working hours; Medium = WhatsApp twice a day; Low = daily email digest. Use mock channels / n8n only.
- Bottleneck insights per department/taluka: load = arrivals ÷ resolution capacity.

### 5.8 Risk-based Closure Verification
1. Officer submits a closure report + evidence (`/closure-report`).
2. Closure Verification Agent checks: evidence present, timestamps, geolocation vs complaint location (where relevant), action text consistent with complaint (LLM, structured), reused evidence (SHA-256 exact + pHash near-duplicate across cases), and "paperwork only" notes (e.g., "task created", "referred") classified as not fixed.
3. FCAW closure_risk combines evidence confidence, officer reliability and complaint history.
4. Low → provisional closure, citizen notified with confirm / dispute link; final after the dispute window; ~10% random audits. High (and always for sensitive) → human verification by citizen + senior officer. Dispute → automatic reopen.
- **Officer Reliability Score** (internal, recommendation only): reopen rate, dissatisfaction, evidence mismatches, closures much faster than the category norm, repeat complaints at the same location after closure. Adjusted for workload and case mix; new officers start neutral (Bayesian smoothing). Used only to set scrutiny level.

### 5.9 Ledger and privacy
- Hash-chained ledger: `hash_i = sha256(canonical_json(record_i) + hash_{i-1})`. `/api/audit-logs/verify` recomputes the chain and reports the first broken link. Daily chain head shown on the admin dashboard.
- Evidence files: SHA-256 stored with case ID, officer ID, timestamp.
- PII redaction middleware for Langfuse + any export: placeholders `[PERSON_1]`, `[PHONE]`, `[EMAIL]`, `[AADHAAR]`, `[LOCATION_REDACTED]`; exact GPS reduced to taluka/zone. A post-redaction check blocks the trace if PII remains.

### 5.10 Insights
- Silent Zone Radar: areas with far fewer complaints than expected from history and neighbours; response-time gaps by taluka and language.
- "Why" card for citizens: why routed, top precedents, ETA range. Officer copilot: draft reply in the citizen's language.

### 5.11 UI
- **Citizen Portal:** chat (text + mic), language switch (mr/hi/en), draft confirmation, track status, confirm / dispute resolution, Why card.
- **Officer/Admin Console:** queue with AI summary, sentiment, confidence, policy-gate reason, FCAW contributions; review queue (duplicates, low confidence, high-risk closures); SLA/escalation alerts; incident groups; Leaflet GIS hotspot map; ledger verify view; officer workload; config switch district ↔ college; time-lapse replay of history.

### 5.12 College config
- `config/college/` with the same CSV schemas: ~15 categories (hostel, mess, exams, accounts, IT, library, ragging, harassment/ICC, mental health…), departments, roster, escalation chain (Warden/HoD → Dean → Principal), location hierarchy campus → block → floor. The engine must run unchanged on it.

---

## 6. Demo scenarios (must work end to end, scripted in `scripts/demo.py`)
1. **Routine auto-resolved case:** Marathi voice complaint → draft → confirm → routed → officer closes with valid evidence → low closure risk → provisional close → citizen confirms.
2. **Sensitive case kept in human review:** women-safety complaint → Shield Mode → human queue; a prompt asking the AI to close it is refused by the policy engine; visible in Langfuse.
3. **Duplicate + escalation:** Hindi and English complaints about the same issue → suggestion → reviewer confirms → linked to an incident; Watchdog reminder → reassignment suggestion → escalation before breach (time-accelerated).
4. Bonus: suspicious closure (very fast + location mismatch) → high risk → citizen disputes → automatic reopen; ledger verify passes.

---

## 7. Phases (each ends demoable + tested + reviewed + committed)

| Phase | Build | Done when |
|---|---|---|
| 0. Foundation | Repo layout, config loader (district/college), DB + CSV seed with validation, synthetic roster/coords/test set, mock API skeleton, hash-chained ledger, PII redaction + Langfuse mask, docker-compose (api, n8n), CLAUDE.md, README skeleton | Seed loads 30/800/20 rows; ledger verify test passes; redaction tests pass; Langfuse trace shows only redacted data |
| 1. Core flow | Text intake + confirmation gate, Policy Guard + Shield Mode, RAG, Router, Auditor, LangGraph wiring, work-orders + mock notifications, Citizen chat + Officer queue (basic) | Demo scenarios 1 (text) and 2 pass in `demo.py` |
| 2. Duplicates + delays | Duplicate pipeline + review queue + incidents, survival delay model, Watchdog checkpoints + cadence, alerts UI | Scenario 3 passes |
| 3. Decision Core | FCAW profiles, shared signal cache, calibration script, closure verification + reliability score, dispute → reopen, evidence hashing | Scenario 4 passes; calibration report generated |
| 4. Reach + depth | Voice (from the reference repo) + missed-call flow, Grievance Graph + root-cause brief, GIS map, Silent Zones, Why card + copilot, college config + switch, time-lapse | Scenario 1 by voice; config switch demo; all tests green |
| 5. Polish | README (setup, architecture diagram, API, rules, limitations), public Langfuse link, `/security-scan`, final `/code-review`, demo video script | Submission checklist complete |

---

## 8. Quality bar
- Every logic module has tests; target ≥ 80% coverage on `app/core`, `app/privacy`, `app/ledger`, policy gate.
- Report metrics in the README: routing accuracy on history, duplicate precision/recall on the multilingual test set, delay model C-index, calibration before/after.
- No secrets in the repo; `.env.example` only.
- Clear error handling: an LLM failure falls back to human review, never to auto-action.

## 9. Open decisions (ask me once, at the start)
1. LLM provider and model (default: Gemini or OpenAI via `LLM_PROVIDER`).
2. Frontend: React (default) or Streamlit for speed.
3. Team split: which phases run in parallel across team members.

Start now: read `CLAUDE.md`, ask the open decisions in section 9, then write `docs/plan.md` with `superpowers:writing-plans`.
