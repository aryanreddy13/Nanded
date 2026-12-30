# Repository Status (`docs/STATUS.md`)

Refreshed: 2026-12-30 · Branch: `Abhinav` · Spec: `AGENTS.md`, `START_PROMPT.md`, `docs/plan.md`.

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

## 3. Known Limitations

**Extensions 02, 04, 05 and 06, open points (2026-12-30):**
- Extension 02 records suspicious text as a warning only; `authorize` and `validate_tool_call` in `backend/app/security/` are not called by any route or agent yet (routes use the existing login and role checks).
- The evidence check compares pictures and metadata. It cannot prove that a repair is real, and place and time inside a photo can be forged or missing; both are only pointed out.
- Reminders and requests to citizens go through mock channels.
- Extension 06 counts places by distance and time. Links between assets are entered by hand, and a possible cause is a rule's suggestion, not a finding.
- Policy files can be picked on a phone, not in the app's browser version.

**Extension 03, open points (2026-12-30):**
- The relevance score is a transparent rule with illustrative weights and asset words, not a trained model; its accuracy on real complaints is unmeasured. A supervisor confirms every plan.
- No program can tell whether a written finding is true. An invented one that names a new configured thing counts, but each kind only once and at most two per round (`written_findings`), so words alone cannot keep a task going round. A real finding whose words are missing from `finding_words` does not count; then a photo does, or the senior officer decides. Photos are compared by picture, not understood.
- The roster has two officer levels. The senior officer is the head of the coordination department unless `senior_officer_id` names another.
- The app's officer tab does the same as the website since the review below; it has not been seen on a real phone.
- `COMPLETED` is final. Rework on a reopened case needs a new task; reopening does not create one by itself, and without one the case can be closed again with a new closure report.
- A supervisor may plan and change tasks of every case, as everywhere else in the system; there is no limit to their own department.
- Task notices use the existing mock channels.

**Extension 01, open points (2026-12-30):**
- **Pending, not implemented: escalation timers.** `escalation_hours` of policy V4 (hours at supervisor and at senior level) is checked, stored and returned by the API, but nothing acts on it. The watchdog still escalates once, at 90% of the deadline.
- **Reopened cases: done.** `due_at` is the original deadline and reopening never moves it. Each reopening adds one `ReworkDeadline` row (`backend/app/core/rework.py`) in the same transaction as the status, history, messages and audit record; its key and a claim on the case's status let only one of several equal rejections through. A policy update moves neither date of a reopened case. The watchdog reminds for the rework, escalates each round once, and still escalates the original deadline. Cases reopened by older code get their original deadline back at the next start (`restore`), and the overwritten date is kept as their rework deadline. The original and earlier rounds come from the recorded work orders and policy changes. Checked with databases made by the two earlier versions of the code, with killed processes and with two servers at once. **Stop all old servers before upgrading**; steps and what cannot be recovered are in the README.
- **Known unsteady test:** `test_no_request_begun_after_an_update_ever_sees_old_rules` wants more than 50 answers during the run. When the development laptop was slow it got 24 to 45 and failed (the same before this change, never an answer from old rules); at other times it passes. Kept unchanged.
- **Two first starts at once on an empty database** can collide in `seed_domain`; one server stops. Not fixed.
- **Not verified:** repeated reminders (not escalations) with several servers have no guard against being sent twice.
- The phone app has not been tried on a real phone since this extension.
- Synthetic coordinates, officer roster, and college history (`synthetic=True`).
- Officer login with passwords and signed tokens (no SSO, no department-scoped access); mock notification channels dispatched via LangGraph.
- The missed-call page (`/call`) simulates the callback; there is no telephony. Category and department names, and timeline notes, exist only in English.
- Photo checks are optional, off by default and not in the Docker image; accuracy on local phone photos is unmeasured. A citizen's photo suggests a category and is kept for the assigned officer and supervisors; photos sent before 2026-12-26 01:12 IST were not stored.
- `closure_risk` calibration rejected by AUC guard (< 0.55) on synthetic proxy labels; illustrative weights retained.
