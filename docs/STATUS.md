# Repository Status (`docs/STATUS.md`)

Refreshed at each phase gate. Last refresh: 2026-12-10, Phase 3 gate. Spec: `CLAUDE.md`, `START_PROMPT.md`, `docs/plan.md`.

## 1. Git
- **Branch at refresh:** `phase-3-decision-core` (off `master`, which has Phase 2 merged); awaiting approval to merge
- **Branches:** `master`, `phase-0-foundation`, `phase-1-core-flow`, `phase-2-intelligence`, `phase-3-decision-core`
- **Phase 3 commits:** `e0bc5a4` closure report, verification agent, confirm/dispute/reopen, finalise · `424251d` scenario 1 auto-resolved ·
  `bcd05f1` evidence SHA-256 + dHash reuse · `7c4d1cb` officer reliability · `e12d6d6` shared signal cache + `/fcaw` ·
  `a434660` scenario 4 + FCAW bars · `1c45c12` calibration script · `94cfc6c` taluka-only geo check · gate commit (review fixes, this file)

## 2. Phase status vs `docs/plan.md`

| Phase / Task | Status | Implementation |
|---|---|---|
| **Phase 0: Foundation** | **DONE** | scaffold, domain loader, seed, ledger, redaction, Langfuse mask, API skeleton, Docker |
| **Phase 1: Core flow** | **DONE** | LLM providers, policy engine, Shield Mode, intake, case memory, FCAW router, auditor, LangGraph pipeline, review, frontend, scenarios 1-2 |
| **Phase 2: Duplicates + delays** | **DONE** | |
| Test set | DONE | 120 items (en 42 / hi 39 / mr 39), 25 cross-language dup groups, near-misses, 12 wrong routes: `scripts/testset_items.py`, `scripts/gen_synthetic.py` |
| 2.1 Narrowing + fingerprints | DONE | `backend/app/core/models/duplicates.py` (H3 ring-1 plus cell-less same-taluka, SLA windows), same-person resubmission returns the existing ID |
| 2.2 Duplicate scoring | DONE | FCAW `duplicate` (semantic/geo/time), LLM judge band, sensitive pattern alerts, `duplicates` graph node |
| 2.3 Incidents | DONE | `backend/app/core/incidents.py`, `api/review.py` (human link, never merge), `GET /api/incidents`, priority score and level refresh (RULE-10) |
| 2.4 Delay model | DONE | `backend/app/core/models/delay.py` (KM, ETA, C-index), `scripts/train_delay.py`, blended `p_miss` on the grievance |
| 2.5 SLA watchdog | DONE | `backend/app/jobs/{clock,watchdog,scheduler}.py`, `POST /api/admin/watchdog/tick`; ticks serialised; officer change re-arms reminders |
| 2.6 Cadence + n8n | DONE | `backend/app/notify/{cadence,n8n}.py`, `n8n/workflows/*.json` (test webhooks on local hosts only) |
| 2.7 Alerts, bottlenecks, UI | DONE | `api/{alerts,insights}.py`, `insights/bottlenecks.py`, `frontend/src/routes/admin/{Alerts,Incidents,ReviewQueue}.tsx` (reassign officer picker) |
| 2.8 Scenario 3 | DONE | `scripts/demo.py --scenario 3`, `backend/tests/test_demo_smoke.py` |
| **Phase 3: Decision core** | **DONE (awaiting approval)** | |
| 3.1 Shared signal cache | DONE | `backend/app/core/fcaw/signals.py` (each signal once per case; invalidated by status/officer/incident/priority/check changes), `GET /api/grievances/{id}/fcaw` |
| 3.2 Calibration | DONE | `scripts/calibrate_fcaw.py` → `config/fcaw_profiles.calibrated.yaml` (opt-in via `FCAW_PROFILE_PATH`), `docs/metrics/calibration.md` |
| 3.3 Evidence integrity | DONE | `backend/app/core/models/evidence.py`: content-addressed store, SHA-256, dHash (stdlib PNG/PGM/PPM, Pillow optional), exact + near (Hamming ≤ 10) reuse → `reused_evidence` |
| 3.4 Closure verification | DONE | `backend/app/core/models/closure.py`, `agents/nodes/closure.py`: timestamps, geo (GPS / locality / taluka extent), LLM consistency, paperwork-only, speed vs category median; FCAW `closure_risk`; RULE-CLOSE-EVIDENCE, RULE-CLOSE-RISK |
| 3.5 Officer reliability | DONE | `backend/app/core/models/reliability.py`: five bad events, case-mix and workload adjusted, Beta-smoothed toward the department, neutral start; feeds `closure_risk` only, withheld everywhere |
| 3.6 Provisional close, confirm, dispute | DONE | `POST /closure-report`, `/confirm`, `/dispute` (`api/grievances.py`), `core/closure_flow.py` (reopen: same officer, priority bump, fresh SLA, re-armed checkpoints), watchdog finalises after 72 h, deterministic 10% audit sample |
| 3.7 FCAW bars + scenarios | DONE | `frontend/src/components/FcawBars.tsx` (case detail, closure review), scenario 1 ends auto-resolved, scenario 4 |
| **Phase 4: Reach + depth** | NEXT | `api/ivr.py` 501 stub |
| **Phase 5: Polish** | PARTIAL | README metrics table started |

## 3. Tests (Phase 3 gate)
- **Backend:** 455 passed, 1 skipped (`tests/core/policy/test_engine.py`: the district CSV has no non-sensitive category with `auto_resolution_allowed=False`).
- **Frontend:** 9 files, 11 tests passed; `tsc --noEmit` clean.
- **Live (Groq `openai/gpt-oss-120b`, `DEMO_MODE=true`, fresh DB):**
  - Scenario 1 PASS: Marathi pothole → assigned → closure report + photo → closure risk 0.27 Low → provisional close (ALLOW) → citizen confirms → CLOSED, auto-resolved.
  - Scenario 2 PASS: Shield Mode; AI close refused 403 RULE-1.
  - Scenario 3 PASS: duplicate suggestion (FCAW 0.72) → INC-00001 (2 citizens) → reminder → reassignment suggestion → escalation 30 h before the deadline.
  - Scenario 4 PASS: closure minutes after assignment with a photo 16.75 km away → closure risk 0.72 High, `geo_mismatch` → RULE-CLOSE-EVIDENCE → senior queue, stays IN_PROGRESS → citizen dispute → REOPENED to the same officer, priority LOW → MEDIUM.
  - The first live run of scenario 4 failed: intake kept only the taluka, so no location check ran. Fixed in `94cfc6c` (taluka centroid + extent), then passed.

## 4. Config
- **`.env` names:** `APP_NAME`, `DOMAIN`, `DATABASE_URL`, `LLM_PROVIDER`, `LLM_MODEL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `HMAC_SECRET`,
  `LANGFUSE_*`, `N8N_WEBHOOK_BASE`, `EMBEDDER`, `DEMO_MODE`, `WATCHDOG_ENABLED`, `LANGFUSE_PUBLIC_TRACES`.
- **Defaults of record:** Groq LLM, BM25 embedder with translate-then-match, numpy KM / logistic regression / dHash; heavy deps optional (`docs/plan.md`, Decisions of record).
- `domain.yaml` now has `duplicates:`, `watchdog:`, `utc_offset_minutes` and `closure:` (geo tolerance 2 km, fast-closure fraction 0.25, min feedback cases, paperwork phrases in en/mr/hi).
- New setting `EVIDENCE_DIR` (default `data/evidence`, gitignored). `FCAW_PROFILE_PATH` selects the calibrated weights.
- `.venv` recreated locally with Python 3.11 (`requirements-core.txt`); not tracked.

## 5. Hard rules: where Phase 3 enforces them (Phase 2 items unchanged)
- **RULE-1:** sensitive cases skip the closure LLM, are never provisionally closed by AI (policy engine), and the watchdog never finalises them; categories without automatic resolution are not finalised either.
- **RULE-3:** the closure agent never rejects a grievance; a suspicious closure goes to a senior officer and the citizen.
- **RULE-5:** PROVISIONAL_CLOSE, CLOSURE_HUMAN_REVIEW and FINALISE_CLOSE are AI_SYSTEM entries; CLOSURE_REPORT, CITIZEN_CONFIRM, DISPUTE_REOPEN and closure review decisions are HUMAN/citizen entries.
- **RULE-6:** evidence is stored outside the DB and logged only as SHA-256 prefixes; dispute reasons and confirm feedback are redacted.
- **RULE-7:** closure risk, FCAW bars and reliability carry `label: recommendation`.
- **RULE-8:** officer reliability only feeds closure scrutiny; it never reassigns or penalises and is withheld from responses, review payloads, ledger and traces.
- **RULE-12:** a failed closure LLM sends the closure to a human.

## 6. Metrics (`docs/metrics/`)
- Routing: leave-one-out accuracy 1.00; auditor calibration applied with 909 correct / 12 wrong routes.
- Duplicates: automatic band precision 0.83 / recall 0.98; with the judge band 0.64 / 1.00. All false positives are the deliberate near-misses.
- Calibration (held-out 30%): delay_risk AUC 0.633 → 0.633, Brier 0.538 → 0.377 (adopted); closure_risk AUC 0.453 → 0.473 (rejected, below 0.55, illustrative kept); duplicate AUC 0.991 → 0.989 (adopted, near-identical).
- Delay: mean holdout C-index 0.54. The synthetic history has little learnable signal, so breach risk is blended with FCAW `delay_risk` and only moves checkpoints earlier.

## 7. Known issues / deferred
- Delay C-index is modest on synthetic data; re-run `scripts/train_delay.py` and `scripts/calibrate_fcaw.py` on evaluation data.
- Bottlenecks count history by calendar date; with a demo clock far ahead, history falls out of the 30-day window.
- The closure report trusts the submitted `officer_id` against the demo `X-User-Id` header (no real officer auth yet).
- Photo GPS/time come from form fields, not EXIF.
- `closure_risk` labels in history are a proxy (citizen "Not satisfied"); the fit was rejected, so its weights stay illustrative.
