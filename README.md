# Nyaya Setu

**Team CharCoal | HackFusion 4.0**

An agentic, multilingual (`mr` / `hi` / `en`) grievance redressal and citizen assistance platform that turns a submit-and-wait portal into a proactive, auditable multi-agent system. Every AI suggestion is checked by a deterministic policy engine, logged to a tamper-evident SHA-256 hash-chained ledger, and traced with fail-closed PII redaction. Runs unchanged on both **district** (Nanded, 30 categories / 28 departments) and **college** (15 categories / 12 departments) configurations.

> **Nyaya Setu Info Booklet & Demo Video:** https://drive.google.com/drive/folders/1x2IXzQirIxQ0aUSLU24g_qPHR21GaBFM?usp=sharing  
> **Demo Script:** [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) · **API Docs:** [`docs/API.md`](docs/API.md) · **Voice Guide:** [`docs/VOICE.md`](docs/VOICE.md)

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
> **Docker:** `docker compose up -d` starts `api` (`:8000`). Then set officer logins: `docker compose exec api python -m app.set_password --all`.  
> **Notifications:** Handled by the LangGraph notification subgraph (`backend/app/notify/graph.py`) using mock delivery channels (`RULE-9`).  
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

## Seven Extensions & Five USPs

| Innovation | Summary & Actual Implementation |
|---|---|
| **USP 01 — Government Scheme Discovery** | Deterministic YAML eligibility matching (`backend/app/core/schemes.py`, `config/<domain>/schemes.yaml`) suggests relevant welfare schemes after complaint classification without storing citizen answers |
| **USP 02 — WhatsApp Gateway (OpenWA)** | Citizen menu (`1` Register, `2` Track, `3` Ask Sevak, `4` Language) via self-hosted OpenWA + signed HMAC webhook bridge (`whatsapp_integration/`) and web portal deep links |
| **USP 03 — Sarvam Voice & Sevak AI** | Call Me Now outbound callback (`backend/app/callback.py`), missed-call IVR, voice-to-intake pipeline (`mr`/`hi`/`en`), and Sevak conversational guide (`/sevak`, `/call`) |
| **USP 04 — Adaptive Priority Engine** | Monotonic weighted sum across 8 `0..100` signals (`sla_violation`, `severity`, `public_impact`, `disputes`, `recurrence`, `hotspot`, `dependency_delay`, `escalations`) in `backend/app/core/priority.py` |
| **USP 05 — Draft Recovery & Idempotency** | Temporary draft autosave with 24h Redis TTL (`backend/app/temp_state.py`) and transactional SQLite `SubmissionIdempotency` preventing duplicate complaints on retry |
| **EXT 01 — Live Policy Updates** | Versioned CSV bundle validation, single-transaction activation, Redis cache invalidation + TTL fallback without server restart (`backend/app/rules/`, `/admin` Policy) |
| **EXT 02 — Prompt Injection & RBAC** | Regex suspicious-pattern detection (`backend/app/security/detector.py`) paired with strict backend RBAC/ABAC/scope enforcement (`authz.py`) — AI proposes, backend authorises |
| **EXT 03 — Solar System Coordination** | Multi-department task DAG (`backend/app/core/tasks.py`) + Taluka Head Solar System visualisation (`TalukaMap.tsx`, `DepartmentTasks.tsx`, mobile SVG `SolarSystemMobile.tsx`) with circular hand-off loop escalation |
| **EXT 04 — Field Verification & Anti-Spoofing** | Before/after repair photos with SHA-256 & perceptual dHash reuse checks, EXIF consistency flags (`backend/app/core/verification.py`), self-approval guard, and citizen final Approve/Dispute authority |
| **EXT 05 — Silent Citizens & Connectivity** | Redis 24h draft persistence + Watchdog reminder & human-verification escalation so citizen silence never auto-closes a case |
| **EXT 06 — Hotspots & Root Cause Graph** | Incident dedup (Pattern A vs Pattern B), configurable Blast Radius $R = R_{\min} + k(S - 1)$ (`backend/app/core/hotspots_ext06.py`), dependency graph, and supervisor-approved inspections |
| **EXT 07 — Smart Escalation & Reopening** | Deterministic L1 -> L2 -> L3 escalation (`backend/app/core/escalation.py`), separate rework SLAs (`rework.py`), preserved original deadlines, and citizen-dispute reopening under the same ID |

## Features Mapped to PS Capabilities & USPs

| PS Capability / USP | Implementation |
|---|---|
| **Multilingual Voice + Text Intake** | `mr` / `hi` / `en` chat, Web Speech live transcript + lazy `/api/tts`, `GroqWhisperSTT` (`whisper-large-v3-turbo`) + `GoogleSTT` WAV fallback, missed-call IVR (`/api/ivr/missed-call`), emergency help: 108/112 call buttons, an email alert to the configured ambulance and police addresses, and queue pinning. The phone's location gives the taluka, and a language change applies to the whole conversation |
| **FCAW Decision Core** | Config-driven weighted profiles (`config/fcaw_profiles.yaml`) for priority, duplicate scoring, delay risk, and closure risk with missing-signal renormalisation and logistic calibration guard |
| **Shield Mode & Policy Guard** | Deterministic `RULE-1..12` engine (`app/core/policy/engine.py`), one-time private case token, text/GPS hidden from the public and from other officers (supervisors see everything), `403` on AI close/reject attempts |
| **Duplicate Narrowing & Incidents** | H3 spatial cell + fingerprint narrowing, FCAW duplicate scoring + LLM judge band, human-approved linking to `Incident` (`RULE-4`: never merges or deletes records) |
| **SLA Watchdog & Delay Survival** | Numpy Kaplan-Meier survival ETA (`DelayModel`), demo-clock-driven escalation cadence (`Critical`/`High`/`Medium`/`Low`), reminders, and LangGraph notification dispatch |
| **Risk-Based Closure & Evidence Integrity** | SHA-256 / dHash image reuse check, geo/time mismatch flags, human verification for high-risk closures, citizen confirm/dispute reopen |
| **Photo Checks** (optional) | Teammate's SigLIP classifier, run locally with faces blurred: a citizen's photo suggests a category (photo kept for the officer, without its GPS details), and an "after" photo that still shows the reported problem sends the closure to a senior officer |
| **Hash-Chained Ledger & Insights** | Tamper-evident `AI_SYSTEM` / `HUMAN` SHA-256 chain (`GET /api/audit-logs/verify`), Leaflet H3 hotspot map (centroids only), networkx Grievance Graph + brief, Silent Zone Radar, Time-lapse replay |
| **Live Domain Switch** | Switch between `district` and `college` configs via sidebar `District | College` toggle or `POST /api/admin/config/switch` |

## Changing the rules while the app runs (policy updates)

Departments, days to resolve, mandatory questions and local rules can change without a restart or a code change. A supervisor opens **Policy** in the officer website, sends the four CSV files (`grievance_category_master.csv`, `department_directory.csv`, `local_rules.csv`, `fields.csv`) and sees what would change before applying it.

- An update is checked completely first. If anything is wrong, every problem is listed with file, row and column, and nothing changes.
- Versions go in order (V2, V3, V4). The same update sent twice does nothing the second time.
- Open cases follow the new version in one database transaction: same ID and history, deadline counted from the day of submission, and the citizen is asked only for what is missing. Closed cases are not touched.
- A reopened case keeps its number, submission time, age and original deadline. Every reopening adds a separate rework deadline, counted from that moment in Indian calendar days: `rework_sla_days` of the category master (optional column), otherwise `rework_sla_days` in `config/<domain>/domain.yaml` (3 days, never more than the category's own deadline). A number written in the category master counts as written, also when it is longer than the category's own deadline; it must be from 1 to 365, or the file is refused. Later policy updates move neither date. An overdue case stays overdue, however quickly the rework is done.
- The database holds every version and decides which is in force. Redis (`REDIS_URL`, optional) only caches them; a change deletes the entries and tells the other servers.

See all of it on a private database, with a real server that is never restarted:

```powershell
backend/.venv/Scripts/python scripts/demo_policy.py
```

The citizen and the department both see what an update did to a complaint ("The rules for this complaint changed": old and new department, old and new deadline, what is asked). The citizen gets one message about it, through the mock channel. The escalation hours of V4 are used by the escalation of Extension 07.

## What happens when a complaint is sent

The complaint is saved first and the citizen gets the number and the first message at once. Five checks then run **side by side** in the background: type of problem, priority, place, similar reports, and the assignment. Each stores its own result, is tried up to three times and never holds up another. When the assignment cannot be done, the case goes to a person. A complaint that fits no category is in the supervisor's Review before any other check has ended.

- Officers see the checks in the case under "Automatic checks"; a supervisor can repeat a failed one. `PROCESSING_WORKERS` (default 8) sets the number of threads. What is to be done stands in the database, so a server that stops loses nothing.
- A person has to answer within `escalation.first_response_hours` (24, `config/<domain>/domain.yaml`) of the submission. The automatic message, opening the case and "seen" do not count; a decision, a report or a status with a real note does. A missed answer goes up once, the usual way; the deadline of the case does not move.

New departments of a policy update get an account of their own; run `python -m app.set_password --all` again so that they can log in.

## Departments, not officers

The portal decides only **which department** gets a complaint; the department does the rest. Each department is one account, and there is one supervisor.

- **Recommendation.** Each department gets points out of 100: kind of problem 45%, things named in the text 25%, earlier cases 20%, workload 10%. The best three are kept with their reasons. Weights and limits: `assignment` in `config/<domain>/domain.yaml`.
- **Clear:** the case goes straight to the department, which accepts it or transfers it with a reason. Going back to a department that had it, a fourth transfer and every confidential case need the supervisor.
- **AI unsure:** in the district the best-scoring department gets the case at once, marked for it to check, and accepts or transfers it (`assignment.unsure_goes_to`).
- **No department fits, the place is outside the area, or the policy wants a person:** the case is in *Uncategorised Complaints* of the supervisor, who can ask several departments at once whether it is theirs, ask the citizen for a detail, and then name the owner and the helpers.
- **24 hours:** somebody has to give a meaningful answer in this time, otherwise the supervisor is told.
- **Learning:** corrected decisions become proposals. Only the supervisor makes one count.
- **Login:** `D001` is the supervisor, `D002` Public Works, `D003` Water Supply and so on in the order of the department list. `accounts.login_ids: department` uses the numbers of the CSV files instead.

```powershell
backend/.venv/Scripts/python scripts/demo_departments.py
```

An older database is converted once at the first start; stop every old server and copy the database first.

## Many reports, one case

The first complaint about a problem is the **main case**, and whoever filed it is the **first citizen**. "N people reported this" stands at the top of the case everywhere and counts different citizens only.

- **The same citizen again:** no second case. They add details, say that it became urgent (the department has 4 hours to answer), or say that it is a different problem.
- **Others nearby** (500 m, or the same place without a location) join with one tap and follow the same number, or say that they **need help themselves**, which makes an urgent case of their own that is never hidden. The position is used for the comparison and not stored.
- **Many at once:** after 5 different citizens in 2 hours the supervisor is told and can announce an **area incident**, which people nearby see on the home page.
- **Only the first citizen approves** or reopens the work. A follower can say "Still a problem at my place". Without an answer the supervisor decides; silence closes nothing.
- **Confidential cases** never take part. On the phone the matching case is read out and "same", "I need help" or "different" is understood.

Limits: `same_problem` in `config/<domain>/domain.yaml`.

```powershell
backend/.venv/Scripts/python scripts/demo_same_problem.py
```

## Several departments on one complaint (department tasks)

A burst pipeline that damaged a road and a streetlight stays **one** complaint. A supervisor opens the case, checks the suggested departments and creates one task for each: Water Supply repairs the pipe, Electricity inspects the light at the same time, Public Works starts only when the water work is completed.

- **Suggestion, not decision.** Every department gets a relevance score: complaint category 45%, asset named in the complaint 30%, works in this place 15%, handled such cases 10%. Nothing is created until a supervisor confirms. Weights, words, order of work and limits are in `config/<domain>/department_tasks.yaml`.
- **Order.** A task becomes ready by itself once everything it waits for is completed, never before. A plan in which tasks wait for each other is refused.
- **Hand-off loops.** A task that comes back to a department that already had it, without anything new, is stopped where it is and goes to the senior officer (`senior_officer_id`, otherwise the head of the coordination department). So does a task handed over 3 times in a row without anything new. Something new is a completed earlier task, new details from the citizen, a photo nobody used before, or a finding. A finding needs a kind (cause, location, ownership and so on) and has to name a thing or a damage from the configured words that nobody mentioned for this case before; each kind counts once and only two findings in words count until a senior officer decides. Any other note is kept in the history but counts for nothing, however long it is. Only the senior officer can release it, and every hand-over stays in its history.
- **Changes.** What a started or completed task waited for cannot be changed any more. A task that has to wait again tells its officer.
- **Reopened cases.** Completed tasks stay as they are. A supervisor adds new tasks for the rework, under the same case number; they are due within the rework days, may wait for old and new tasks, and the case closes only when they are completed too.
- **Closing.** The case stays open until every mandatory task is completed. After that the officer submits the final report, the citizen approves it and the supervisor gets it by email.
- **Where.** Officers: **Department tasks** in the menu and inside each case. Only a supervisor also gets the solar system view inside a case (case = sun, departments = planets, arrows = what waits for what; website only). Citizens: **Track**, on the website and in the phone app, as a list without officers, reasons or scores.

See every step on a private database with a real server:

```powershell
backend/.venv/Scripts/python scripts/demo_tasks.py
```

Upgrading needs nothing but a restart: six tables are added (`departmenttask`, `taskdependency`, `tasktransfer`, `taskevent`, `taskrequest`, `taskevidence`), `outboxmessage` gets the empty column `claimed_at`, and no existing record is changed. Copy the database first and stop every old server: an old version does not know the tasks and would let such a case close.

## Upgrading a database from before rework deadlines
1. **Stop every old server that uses the database.** One that keeps running can still overwrite an original deadline, and that is not repaired later.
2. Copy the database while nothing uses it (the `.db` file, with `.db-wal` and `.db-shm` if they are there).
3. Start one new server. It adds the table `reworkdeadline` and the column `grievance.rework_due_at`, and brings over the cases that were reopened before: all of them or none. If the start is interrupted, start it again.
4. Check that `GET /api/audit-logs/verify` answers `"ok": true`, then start the other servers.

To go back, stop the servers, put the copy in place and start the old version. Do not run the old version on an upgraded database.

Reopening used to overwrite the original deadline. It is put back from the work orders and policy changes recorded at the time, and so is the deadline of each earlier round. What older records cannot give back:
- Without such a record the original is worked out from the days the first reopening gave, and the case's history says so. It is wrong if the category's days changed between the submission and that reopening.
- An earlier round without any record is left out; the others keep their numbers.
- The policy version of earlier rounds, and the times of the reminder markers that reopening used to delete. The alerts, messages and audit records of those reminders are all still there.

## Citizen login (Twilio code)
On the website and in the phone app, posting, tracking, reminders and Seva Sathi calls need a login with an Indian mobile number. Emergency numbers do not. Twilio Verify texts a code and checks the one typed in; only a match logs the citizen in.
1. Create a [Twilio](https://www.twilio.com/try-twilio) account and copy the **Account SID** and **Auth Token** from the console's home page.
2. Create a service in the [Verify console](https://www.twilio.com/console/verify/services) with the SMS channel on, and copy its **Service SID** (`VA...`).
3. Put them in `.env` as `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_VERIFY_SERVICE_SID`, and restart the backend.

There is no login without a code. A Twilio trial account sends codes only to numbers on its Verified Caller IDs list, and only while it has credit.

A trial account sends 40 free verifications in 30 days, only to numbers verified in that account (up to 5). After upgrading, each login costs $0.05 plus the SMS. The server keeps only an HMAC of the number, and identity-hiding cases keep nothing. The phone app has the same login; the voice agent and `scripts/demo.py` call the API without it.

## Closing a case, confidential cases and reports
- **Closing:** the citizen presses *Confirm resolved* and enters a code texted to their phone; only then is the case closed. A confidential case stores no phone number, so it needs its private case code as well. Without Twilio set up, the login or case code is enough.
- **Final reports:** the officer's note and photos go straight to the citizen for approval (`closure.approval` in `domain.yaml`); after it the supervisor gets the full report by email. The same report (SHA-256 of case, officer, note and photos) is never filed twice, and only one can wait for review.
- **Final report:** with `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` (or `RESEND_API_KEY` with a verified domain), each closed case is emailed once to `SUPERVISOR_EMAIL`, `OFFICER_EMAIL` and `CASE_REPORT_EMAIL` with everything recorded about it and its photos. Confidential cases are masked: no exact position, no photos. The mail is a readable letter (`backend/app/notify/report_page.py`); the complete record is attached as a text file.
- **Which cases are confidential:** what the category list marks, plus the categories named in `always_sensitive` (`config/<domain>/domain.yaml`).
- **Confidential cases:** when one is filed, `SUPERVISOR_EMAIL` and `OFFICER_EMAIL` are told at once, and `PAGERDUTY_ROUTING_KEY` makes PagerDuty phone the supervisor until somebody answers or the case is assigned. None of these says what the case is about.
- **PagerDuty setup:** *Services > Service Directory > New Service*, choose the **Events API V2** integration, copy its Integration Key. In your profile add a phone number, then under *Settings > Notification Rules* add a high-urgency rule: 0 minutes, phone.

## Verification of Repairs (Extension 04)
An officer reports a repair with words and photos marked *before* or *after*. The evidence check compares them (reused, identical, cropped or edited photos, place and time inside the photo) and answers PASS, FLAGGED, INSUFFICIENT_EVIDENCE or MANUAL_REVIEW_REQUIRED, always as a recommendation.
- **The citizen** sees the complaint, what was done, the photos and the date in Track, then accepts, or says with a reason what is not fixed. The same case reopens with its number, original deadline and history, and one rework.
- **No answer** never closes a case: after the reminders it waits for a person (*Verification*). Sensitive cases and citizens who cannot be reached are not waited for.
- **A supervisor** can send an officer who did not do the repair to look, ask for better evidence, reopen the case, or accept it after an inspection that found it repaired.

## Priority, reopening and escalation (Extension 07)

A citizen who is not satisfied reopens the **same** complaint. It goes one level up (duty officer, supervisor, senior officer), gets a new
deadline and a new priority score, and keeps its number, its original deadline and its whole history. A missed deadline does the same. When the
senior officer misses the deadline too, the case is marked for human intervention and the district authority is told once.
Officers see this under *Priority & escalation* and in every case; citizens see the stage in plain words.

```
backend/.venv/Scripts/python scripts/demo_escalation.py
```

runs the whole story on a private database and a real server; only the demo clock moves. Weights, levels and hours:
`config/<domain>/domain.yaml`; calculation: `docs/API.md`. **After upgrading**, the first watchdog pass hands up open cases whose
deadline is already over. New tables are added at startup.

## The Taluka Head's map of departments

The overview of a Taluka Head shows all departments around the Taluka Administration. The nearer a department stands, the larger the share
of its own work that involves others. Every link and every department opens the records behind it. Who is a Taluka Head stands in
`taluka_heads` of `config/<domain>/domain.yaml`; nobody else gets the map, neither on the screen nor from the server. The app does not show the map. Calculation: `docs/API.md`.

## Seva Sathi: Call Back, helpline, WhatsApp
`/call` on the website and Seva Sathi in the app offer three ways: a call back to the citizen's own phone, the helpline +91 80642 78961, and a WhatsApp chat.

Call Back is a real, paid call through Sarvam's Instant Outbound API. `POST /voice/callback/request` (main server, :8000) calls only the number the citizen logged in with, only after consent, at most once in 5 minutes, 3 times a day per phone and 30 times a day in all. An answer that does not say whether the call was placed counts as placed and is never tried again.

Its settings are in the private file `%USERPROFILE%\.nyaya-setu\seva-sathi.json`, never in the repository: besides `orgId`, `workspaceId`, `appId`, `apiKey` it needs `connectionId`, `agentPhoneNumber`, `appVersion` (a number) and `outboundEnabled`. After a new agent version is deployed, or to check the settings (reads only, makes no call):
```
backend\.venv\Scripts\python scripts\check_callback.py [--save]
```
Every WhatsApp button opens a chat with the number in `WHATSAPP_URL` (`frontend/src/utils/callback.ts`, used by the website and the app). The chat is answered only while that number is linked to the WhatsApp service: [whatsapp_integration/README.md](whatsapp_integration/README.md).

A call that broke off can be continued within 24 hours from the same phone by saying what it was about, once the agent's tools are set up: [docs/sarvam_recovery_setup.md](docs/sarvam_recovery_setup.md). It needs Redis (`VOICE_REDIS_URL` in `voice_integration/.env.voice`); without it, reporting and tracking by voice work as before.

## Citizen App (Expo Go)
The app has the website's pages for citizens (home, phone login, Post, Track with reminders, the reported repair with its photos and closing by code, Seva Sathi and Sevak) and, for a department that logs in there, its cases: accept, transfer, answer the citizen and submit the final report. Most supervisor work is on the website. Both use the same server addresses and answer types (`frontend/src/api/types.ts`); officer screens are in English. Talking online in the app needs `EXPO_PUBLIC_VOICE_URL`, an https address of `voice_integration`; the simulated call stays as a fallback. Call Me Now needs neither.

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
| 8 | AI makes the first assignment only; departments transfer | `backend/app/core/policy/engine.py:evaluate` (`RULE-8`), `backend/app/api/handover.py` |
| 9 | No placeholder contacts dialled | `backend/app/notify/channels.py:Notifier.send`, `api/catalog.py:departments` |
| 10 | Priority uses distinct citizens, not raw count | `backend/app/core/routing.py:priority_signals`, `core/incidents.py:refresh_priority` |
| 11 | Config-driven (`district` & `college`) | `backend/app/domain/loader.py:load_domain`, `config/district/`, `config/college/` |
| 12 | LLM failure / low confidence → human review | `backend/app/core/policy/engine.py:evaluate` (`RULE-12`), `agents/graph.py`, `api/grievances.py` |

## Evaluation Metrics (`docs/metrics/`)

| Metric | Measured Result | Honest Synthetic-Data Note |
|---|---|---|
| **Routing (leave-one-out)** | **1.00** (`routing_district.json`) | Auditor conformal calibration applied (909 correct / 12 wrong routes). |
| **Duplicates (120-item test set)** | Auto band: **P=0.842 / R=1.00**; +Judge band: **P=0.716 / R=1.00** (`duplicates.json`) | BM25 over `english_text`; false positives are deliberate same-locality near-misses. |
| **Delay survival (KM holdout)** | Mean C-index **0.542** (`delay.json`, 800 cases, 304 censored) | Synthetic history has limited learnable signal; blended with FCAW `delay_risk`. |
| **FCAW calibration (30% holdout)** | `delay_risk` AUC 0.633→0.633 (Brier 0.538→0.377); `duplicate` AUC 0.991→0.989 (`calibration.md`) | `closure_risk` (AUC 0.453→0.473) rejected by guard (< 0.55); illustrative weights kept. |

## Langfuse Observability (Scenarios 1–4)
Public masked traces from the live Groq run (`LANGFUSE_PUBLIC_TRACES=true`, all PII/GPS stripped by `langfuse_mask`):
- **Scenario 1 (`NS-000001`):** https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614
- **Scenario 2 (`NS-000002`, Shield Mode):** https://cloud.langfuse.com/trace/45b6182f434c0f4779f08aa861e70c80
- **Scenario 3 (`NS-000003` / `NS-000004`, Duplicate + Watchdog):** https://cloud.langfuse.com/trace/8f25ea8732f81b6ad1f36a3eb3ccf445 · https://cloud.langfuse.com/trace/a412f3d472b94684b2109b2a983ebd56
- **Scenario 4 (`NS-000005`, Closure Dispute):** https://cloud.langfuse.com/trace/267b8ebf84a62a103e4c9098aec0d2a4

## Known Limitations

**Reopened cases and policy updates (2026-12-30)**
- `test_no_request_begun_after_an_update_ever_sees_old_rules` (`backend/tests/rules/test_two_servers.py`, needs `REDIS_SERVER`) fails when the computer is slow or busy, and passes otherwise: it wants more than 50 answers during the run, and one laptop gave 24 to 45, with the code before this change as well. No answer ever came from old rules. The test is kept as it is.
- Two servers that start for the first time at the same moment on an *empty* database can collide while the sample data is written (`UNIQUE constraint failed: seedcategory.category_id`), and one of them stops. Start one first. The two-server tests fail now and then for this reason.
- The original deadline is judged by the final closing, so a citizen who confirms late can turn it into a missed one. A rework counts as done when the report is accepted, so the time of a review counts too.
- Not verified: the phone app on a real phone since these changes; and repeated reminders (not escalations) with several servers, which nothing in the code keeps from being sent twice.

**Other**
- **Synthetic data:** Locality coordinates, and college history are synthetic (`synthetic=True`).
- **Accounts:** the supervisor and each department log in with a password (salted scrypt hash) and an 8-hour signed token. `--all` gives every account the same password, which is for demos only; use `--account <login ID>` for individual ones. There is no SSO and no self-service reset yet.
- **Public tracking:** Anyone with a grievance ID can see its status and redacted description (hidden for sensitive cases).
- **Places:** citizens can name any of Maharashtra's 358 talukas, or Mumbai (`data/district/maharashtra_talukas.csv`, from the Marathi and English Wikipedia lists). A case from outside Nanded goes to the supervisor, who chooses the department.
- **Category check:** the assistant always makes its best guess, allowing for misheard speech. Below `min_confidence` it asks "Is your complaint about this?"; above it, it says what it understood and the citizen can change it. Yes/no words are in `config/intake_rules.yaml`.
- **Complaint photos:** take one with the camera or choose one from the device (shown when `VISION_PROVIDER=siglip`). The photo suggests a category and is shown to logged-in officers with the case. Its hidden GPS details are removed. Photos of confidential complaints are not run through the photo model; only the assigned officer and supervisors can see them.
- **Case updates:** each status change records a WhatsApp message to the citizen in their language and a JSON work order, escalation or closure call to the department's `MOCK-WEBHOOK-*` address (`backend/app/notify/updates.py`). The LangGraph notification subgraph dispatches them through mock channels (`delivered (mock)`).
- **Recurrence alert:** `min_cases` separate cases of one problem in one taluka within `window_days` raise an alert (`recurrence` in `config/<domain>/domain.yaml`).
- **Mock notifications:** Outbound alerts write to `OutboxMessage` and are dispatched by the LangGraph notification subgraph through mock channels only (`RULE-9`). No real SMS, call or email is sent, except emergency alerts when `RESEND_API_KEY` is set.
- **Emergency alerts:** these are emails to the addresses in `.env`, not a connection to the real 108 or 112 services, so the call buttons are always shown. The alert contains the citizen's words, and the location, name and phone when known. None of these is stored or logged by the alert. A missed call gives no location.
- **Officer sound:** the browser plays the new-task beep only while the console is open, and after one click on the page.

## Roadmap
- SSO for departments.
- Live telephony / SIP trunking adapter for missed-call IVR and WhatsApp Business API webhook integration.
- Optional on-device `WhisperSTT` + `multilingual-e5-small` deployment profile for air-gapped environments.

## Team CharCoal (HackFusion 4.0)
- **Danish Jain**
- **Aryanreddy Nalload**
- **Abhinav Dubey**
- **Harsh Singh**

For the full architecture overview, showcase video, and booklet, see **[Nyaya Setu Info Booklet & Demo Video](https://drive.google.com/drive/folders/1x2IXzQirIxQ0aUSLU24g_qPHR21GaBFM?usp=sharing)**.
