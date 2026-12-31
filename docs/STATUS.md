# Repository Status (`docs/STATUS.md`)

Refreshed: 2026-12-30 · Branch: `department-routing` · Spec: `AGENTS.md`, `START_PROMPT.md`, `docs/plan.md`.

## 1. Phase Status vs `docs/plan.md`

| Phase | Status | Highlights |
|---|---|---|
| **Phase 0: Foundation** | **DONE** | Domain loader, CSV seed (30/800/20), hash-chained ledger, PII redaction + Verhoeff, fail-closed Langfuse mask, Docker |
| **Phase 1: Core Flow** | **DONE** | Groq/Gemini/OpenAI/Fake LLM, deterministic policy engine (`RULE-1..12`), Shield Mode, BM25 Case Memory, FCAW router, conformal auditor, LangGraph pipeline, Citizen/Admin UI, Scenarios 1–2 |
| **Phase 2: Duplicates + Delays** | **DONE** | H3 narrowing + fingerprints, FCAW duplicate scoring + judge band, human-linked incidents, KM survival delay model, SLA watchdog + demo clock, cadence + LangGraph notify, alerts/bottlenecks, Scenario 3 |
| **Phase 3: Decision Core** | **DONE** | Shared signal cache, logistic FCAW calibration + guard, SHA-256/dHash evidence reuse, closure verification, Bayesian officer reliability, confirm/dispute/reopen, FCAW bars, Scenario 4 |
| **Phase 4: Reach + Depth** | **DONE** | Web Speech live transcript + async `/api/tts` + `GroqWhisperSTT` (`whisper-large-v3-turbo`) & `GoogleSTT` WAV fallback (`mr-IN`/`hi-IN`/`en-IN`), custom audio player, missed-call IVR, `college` domain (15 cats/12 depts) + header & settings switch, H3/Leaflet GIS hotspot map, Why card + officer copilot, networkx Grievance Graph + brief, Silent Zone Radar, Time-lapse replay, bottlenecks demo-clock fix, complete `mr`/`hi` catalogs + coverage test, emergency `108/112` banner & queue pin/dedupe, priority floor tooltip, civic indigo/saffron Citizen & Admin sidebar UI |
| **Phase 5: Polish** | **DONE** | `README.md` (fresh-clone verified 5-cmd setup, Mermaid architecture, PS/USP map, rules map, metrics table, Langfuse trace links, limitations, roadmap, team), `docs/VOICE.md`, `docs/DEMO_SCRIPT.md`, `docs/API.md`, `scripts/reset_demo.ps1`, `LICENSE` (MIT), `docs/STATUS.md` |

## 2. Verification Results
- **2026-12-31, emergency alerts:** go out by themselves for every emergency word (complaint page, app, chat helper, calls); the button is left only for an alert that failed. General talk ("may cause an accident", "fire station") shows 108 and 112 and alerts nobody. Tested with a stand-in; no real alert was sent.
- **2026-12-31, no demo login:** citizens get in only with the code from the SMS (website and app); needs a Twilio account with credit. WhatsApp is shown only once it is set up.
- **2026-12-31, one look:** website, department pages, both logins and the phone app share green tops, menus and buttons; yellow only for notes and the current stage, red only for emergencies (`.page-top` in `frontend/src/index.css`, `Top`/`Band` in `mobile/src/components/ui.tsx`).
- **2026-12-31, scheme suggestion after a complaint:** six schemes in `config/district/schemes.yaml`, website and app, fixed rules without a model. Backend and voice 1,502 passed (13 Redis tests skipped there, run separately and passed); website 237 passed, build works; app 71 passed. Tried in a browser on a private copy; not on a phone. Relief amounts for 2026-31 could not be read, so none is shown.
- **2026-12-30, interrupted voice calls:** continued by calling phone and description within 24 hours, without a code; server side done and tested; the Sarvam agent still needs the tool `continue_complaint` and its new prompt (`docs/sarvam_recovery_setup.md`). No real call was made.
- **Backend (`pytest --cov=app/core --cov=app/privacy --cov=app/ledger -q`):** **688 passed, 2 skipped**; **95% coverage** at the last coverage run (497 tests) across `app/core`, `app/privacy`, `app/ledger`, `app/core/policy` (all modules ≥ 83%).
  - Skipped: `tests/core/policy/test_engine.py:43` (district CSV has no non-sensitive `auto_resolution_allowed=False` category) and `tests/api/test_skeleton.py:54` (`UNIMPLEMENTED` is empty; all Phase 0–4 routes implemented).
- **Frontend (`npm test -- --run` + `npx tsc --noEmit` + `npx vite build`):** **84 tests passed**; TypeScript clean; production build succeeded. Every citizen and officer page was redesigned and checked in a browser at desktop and phone widths; citizen pages in mr, hi and en.
- **Live Groq (`openai/gpt-oss-120b`, `DEMO_MODE=true`, `LANGFUSE_PUBLIC_TRACES=true`, fresh DB):**
  - **District Scenarios 1–4:** All **PASS** (`NS-000001`..`NS-000005`, ledger verify ok at 69 entries).
  - **College Switch + Scenarios 1–2:** Switch `200`, mess `C102` → `NS-000001` `ASSIGNED`; ragging `C109` → `NS-000002` `HUMAN_REVIEW`, `has_token=True`.
  - **Intake Latency (live Groq):** `en` 808–1091 ms, `hi` 665–913 ms, `mr` 713–1252 ms; WAV `GroqWhisperSTT` fallback `stt_ms=794.1 ms` (total 897 ms).
  - **Public Langfuse Traces:**
    - `NS-000001`: https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614
    - `NS-000002`: https://cloud.langfuse.com/trace/45b6182f434c0f4779f08aa861e70c80
    - `NS-000003`: https://cloud.langfuse.com/trace/8f25ea8732f81b6ad1f36a3eb3ccf445
    - `NS-000004`: https://cloud.langfuse.com/trace/a412f3d472b94684b2109b2a983ebd56
    - `NS-000005`: https://cloud.langfuse.com/trace/267b8ebf84a62a103e4c9098aec0d2a4
- **2026-12-26, live Groq, fresh DB:** scenarios 1-4 PASS; a Hindi missed call about Mumbai is accepted, registered and sent to a supervisor; ledger verifies.
- **Added after comparing with the problem statement:** citizen updates on each status change, department mock-webhook calls, recurrence alerts, bottlenecks on the Officers page, similar past cases, sent messages and trace link in the case view, all 358 Maharashtra talukas.
- **Citizen app (`mobile/`, Expo SDK 58):** 20 tests passed, types clean, expo-doctor 20/20, Android and iOS bundles export; screens checked in a browser at phone size, not yet on a real phone.
- **Emergency alerts, location, language change, photos for officers, assignment and officer beep (2026-12-26):** checked live with a stand-in mailer. No real alert email has been sent yet.
- **Photo checks (`VISION_PROVIDER=siglip`, Windows CPU):** the port gives the same top class as the teammate's original engine on 238 of 238 readings (119 of their sample photos in both domains; largest confidence gap 0.014), about 0.5 s per photo. This is a port check, not an accuracy measurement: most of those photos were used in training.
- **Security Pass:** Working tree and full `git log --all -p` secret scan returned 0 matches; no PII or exact GPS in Langfuse traces or public endpoints; CORS restricted to localhost (`5173`).
- **Extension 01, live policy and schema changes (2026-12-30):** `scripts/demo_policy.py` PASS (35 checks, one server process throughout), alone and with a Redis-protocol test server; `scripts/check_policy_cases.py` agrees on 24,000 of 24,000 supplied cases; website 110 and app 35 tests passed. **Audited the same day** (`backend/tests/rules/test_audit.py`, `test_two_servers.py`): run against a real Redis 8.12.2 with two server processes, killed processes and database failures; the defects found are fixed; backend 841 tests, 2 skipped. Open points: section 3.
- **Extension 03, department tasks and hand-off loops (2026-12-30, not committed yet):** `scripts/demo_tasks.py` PASS (28 checks, real server process); backend 1058 passed and 2 skipped, including 16 two-server tests with a real Redis; website 133 and app 37 tests passed; the Extension 01 demo still passes (35 checks) and the 24,000 policy cases still agree. A database made by the previous commit got the six new tables with its complaint, history and audit chain unchanged. The audit before the commit also fixed two faults that were there before: two servers could each deliver the same message, and the ledger lock and the database lock could wait for each other until an action failed ("database is locked").
- **Review of Extensions 02 to 06 and of the app (2026-12-30, not committed yet):** server suite passed in seven parts (16 of them with a real Redis), website 146 and app 53 tests passed, types clean; all officer sections of the app and the main ones of the website opened in a browser against a private server with made-up cases. New regression tests: `backend/tests/verification/test_flow_api.py`, `backend/tests/api/test_review_oct.py`, `mobile/tests/officer-screen.test.tsx`, `mobile/tests/staff.test.ts`.
- **Extension 07 and the Taluka Head's map (2026-12-30, not committed yet):** `scripts/demo_escalation.py` PASS (24 checks, real server, demo clock); backend 1215 passed and 2 skipped, including 17 tests with a real Redis and two servers; website 165 and app 57 tests passed, types clean, both build; demos of Extensions 01 (35 checks) and 03 (28 checks) and 24,000 of 24,000 policy cases still pass. Overview, map, panels, escalations, case history and the citizen's page opened in a browser on website and app (app as a web build) with made-up cases. Also fixed on the way: two servers starting at once on an empty database, and a delivered message that could be sent again when the database stayed locked for over ten seconds while its delivery was being recorded.

- **Parallel checks and the 24-hour answer (2026-12-30):** tests in `backend/tests/processing` (17), among them five checks inside at the same moment, a slow model, a check that fails, a stopped server and two reports at once. The demos of Extensions 01 (35 checks), 03 (28) and 07 (24) pass.
- **Fault found and fixed in the demo scripts (2026-12-30):** on Windows an empty variable is not inherited, so the private demo servers read the real keys of `.env`. Earlier runs may have sent real notices (PagerDuty, email) about made-up cases. `backend/tests/test_demo_quiet.py` guards it.

- **Departments instead of officers, and one case for one problem (2026-12-30, not committed):** `scripts/demo_departments.py` PASS (33 checks) and `scripts/demo_same_problem.py` PASS (23 checks), both with a real server process. Complete test results, run on 2026-12-31: backend and voice 1,499 passed and 3 skipped (with a real Redis), website 233 passed and built, app 69 passed, types of both clean.
- **Told at once, and a faster form (2026-12-31, not committed):** what a citizen adds, an urgent request and a reminder are announced to the department of the case (asked every 5 seconds) and appear in the open case. Speech and the AI no longer hold up other requests (`backend/tests/same/test_told_at_once.py`). The website calls `127.0.0.1` by default, since `localhost` cost 0.2 s per connection on Windows. Both supervisor maps show a running time, or "Not live" without a connection.

## 3. Known Limitations

**Departments, open points (2026-12-30):**
- There is one supervisor account for each domain. The older notes below that speak of officers, a roster or sub officers describe the time before; today every department is one account.
- The weights of the recommendation (kind of problem 45%, things named 25%, earlier cases 20%, workload 10%) are set by hand, not trained; their accuracy on real complaints is unmeasured.
- When several departments are asked, each writes its finding and evidence as text. Photos can be added only later, with the tasks or the report.
- Learning only makes proposals. Nothing changes until the supervisor accepts one.
- The project has no Firebase, ChromaDB or ward list. Records are in SQLite, similar reports are found with the project's own embeddings, Redis is optional.
- Sanitation and health cases are still in `always_sensitive`, so a transfer of one needs the supervisor.
- The login numbers are one higher than the department numbers of the CSV files (D002 logs in as Public Works, which is department D001 there). `accounts.login_ids: department` makes them equal.

**One case for one problem, open points (2026-12-30):**
- Without a location, only the taluka and the locality are compared, and the citizen is always asked "Is it this one?".
- The spoken answers "same", "I need help" and "different" are recognised from word lists in English, Hindi and Marathi (`core/same_problem.py`); anything else is asked again. The Sarvam agent has not been tried with it in a real call.
- Somebody who calls without a number is asked for it before they can join. Personal help never waits for a number.
- Messages to followers go through the mock channels.
- The app was tested with automated tests, not on a real phone.

**Parallel checks, open points (2026-12-30):**
- The project has no Firebase, no ChromaDB and no ward list. The records are in SQLite, similar reports are found with the project's own embeddings, and the place is taluka, locality and map cell. The database also gives each check to one worker, so Redis is not needed for it.
- The assignment itself was not changed. It does not use the results of the other checks.

**Extension 07 and the map of departments, open points (2026-12-30):**
- All weights and limits are expert-defined starting values, not scientifically validated.
- The senior officers, and which officer is a Taluka Head, are made-up demo entries (`officer_roster_senior.csv`, `taluka_heads`).
- The district authority is told through the mock channel; there is no real address.
- A score is lowered only by a supervisor with evidence. It does not go down when a hotspot calms down by itself.
- The map needs at least three separate incidents of a department before it gives a score. Resource links rest on asset connections entered by hand and on inspections.
- Not seen on a real phone yet.

**Extensions 02, 04, 05 and 06, open points (2026-12-30):**
- Extension 02 records suspicious text as a warning only; `authorize` and `validate_tool_call` in `backend/app/security/` are not called by any route or agent yet (routes use the existing login and role checks).
- The evidence check compares pictures and metadata. It cannot prove that a repair is real, and place and time inside a photo can be forged or missing; both are only pointed out.
- Reminders and requests to citizens go through mock channels.
- Extension 06 counts places by distance and time. Links between assets are entered by hand, and a possible cause is a rule's suggestion, not a finding.
- Policy files can be picked on a phone, not in the app's browser version.

**Officer screens and 3D map (2026-12-30):**
- Ordinary officers have three sections: overview (figures, own recent activity), own grievances, own tasks. Priority & escalation is refused to them by the server; hotspots and alerts only left their menu, their endpoints still answer as before.
- In the roster no taluka is covered by two ordinary officers of one department, so a work order from an officer does not check the taluka. The owner of the case never changes that way (RULE-8).
- The map of departments is a 3D scene on the website. Only supervisors see it, there and inside a case; citizens and ordinary officers get the same facts as a list.
- The officer's report goes straight to the citizen; no supervisor or inspection stands in between, also for confidential and urgent cases, and for reports whose photos raised a question. What the checks found is noted in the answer to the officer, the verification view and the audit log. The random 10% audits do not apply in this order.
- The final report by email goes to the addresses in `.env` (supervisor, officer, `CASE_REPORT_EMAIL`), through Gmail or Resend; the roster holds no email addresses of supervisors.
- An anonymous citizen's name is masked only after cue words ("my name is", "Mr"); a name written any other way in the text stays readable, and the form says so.
- Approving and refusing a repair both need the phone code. Without Twilio keys no code can be asked for and both work without one.
- The app opens with a login: citizen (phone code) or officer (ID and password). A citizen then gets the three citizen tabs, an officer only the officer screens (`mobile/src/components/Start.tsx`).
- In the app every officer, a supervisor too, sees only the own cases and submits their final report. Everything else, such as acknowledging, assigning, reviewing and asking for the details of an anonymous citizen, is on the website.
- (Since 2026-12-30 drainage and disaster management are ordinary again, five district categories remain.) `always_sensitive` (domain.yaml) makes every problem of seven district and three college categories sensitive, by the office's decision. The supplied policy files mark most of these as ordinary, so 2,668 of the 24,000 supplied cases get protection beyond the README's answer; everything else agrees. An empty list gives the README's answers. Hotspots, recurrence, duplicate search and the map of departments leave sensitive cases out, so sanitation, drainage, health and flooding no longer appear there.
- Sample data on the map is made up and labelled; it is shown first only while no real record connects two departments.

**Extension 03, open points (2026-12-30):**
- The relevance score is a transparent rule with illustrative weights and asset words, not a trained model; its accuracy on real complaints is unmeasured. A supervisor confirms every plan.
- No program can tell whether a written finding is true. An invented one that names a new configured thing counts, but each kind only once and at most two per round (`written_findings`), so words alone cannot keep a task going round. A real finding whose words are missing from `finding_words` does not count; then a photo does, or the senior officer decides. Photos are compared by picture, not understood.
- The senior officer is the head of the coordination department unless `senior_officer_id` names another.
- Department tasks are on the website only.
- `COMPLETED` is final. Rework on a reopened case needs a new task; reopening does not create one by itself, and without one the case can be closed again with a new closure report.
- A supervisor may plan and change tasks of every case, as everywhere else in the system; there is no limit to their own department.
- Task notices use the existing mock channels.

**Extension 01, open points (2026-12-30):**
- **Escalation timers: done** (Extension 07). `escalation_hours` of the active policy sets how long a case stays at supervisor and senior level.
- **Reopened cases: done.** `due_at` is the original deadline and reopening never moves it. Each reopening adds one `ReworkDeadline` row (`backend/app/core/rework.py`) in the same transaction as the status, history, messages and audit record; its key and a claim on the case's status let only one of several equal rejections through. A policy update moves neither date of a reopened case. The watchdog reminds for the rework, escalates each round once, and still escalates the original deadline. Cases reopened by older code get their original deadline back at the next start (`restore`), and the overwritten date is kept as their rework deadline. The original and earlier rounds come from the recorded work orders and policy changes. Checked with databases made by the two earlier versions of the code, with killed processes and with two servers at once. **Stop all old servers before upgrading**; steps and what cannot be recovered are in the README.
- **Unsteady test: fixed.** `test_no_request_begun_after_an_update_ever_sees_old_rules` counted too few answers when updates were fast; it now pauses between updates. Its limits are unchanged.
- **Two first starts at once on an empty database: fixed** (`seed_if_needed`); one fills it, the others wait.
- **Not verified:** repeated reminders (not escalations) with several servers have no guard against being sent twice.
- The phone app has not been tried on a real phone since this extension.
- Synthetic coordinates, officer roster, and college history (`synthetic=True`).
- Officer login with passwords and signed tokens (no SSO, no department-scoped access); mock notification channels dispatched via LangGraph.
- Call Me Now (`/call`) is written against Sarvam's documentation and tested with a stand-in; no real outbound call has been made yet. Its limits are counted by one server process, in `.superpowers/callbacks.json`. WhatsApp has no number and no answering side yet. Category and department names, and timeline notes, exist only in English.
- Photo checks are optional, off by default and not in the Docker image; accuracy on local phone photos is unmeasured. A citizen's photo suggests a category and is kept for the assigned officer and supervisors; photos sent before 2026-12-26 01:12 IST were not stored.
- `closure_risk` calibration rejected by AUC guard (< 0.55) on synthetic proxy labels; illustrative weights retained.

**Changes of 2026-12-31:**
- An unsure case goes to the best-scoring department at once (`assignment.unsure_goes_to: department`, district). The supervisor still gets what fits nowhere, what lies outside the area and what a local rule of the policy marks for review.
- `questions_off` in `config/district/domain.yaml`: questions of a policy that no citizen is asked.
- The live database holds 42 made-up sample cases, NS-000024 to NS-000065, so that no department is empty. D009 owns no category in policy V3; its two were assigned to it by the script.
