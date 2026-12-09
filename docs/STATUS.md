# Repository Status (`docs/STATUS.md`)

Refreshed at each phase gate. Last refresh: 2026-12-10, Phase 2 gate. Spec: `CLAUDE.md`, `START_PROMPT.md`, `docs/plan.md`.

## 1. Git
- **Branch at refresh:** `phase-2-intelligence` (merged into `master` after this gate)
- **Branches:** `master`, `phase-0-foundation`, `phase-1-core-flow`, `phase-2-intelligence`
- **Phase 2 commits:** `fa8157b` plan decisions and server scripts · `d09b1dd` 120-item test set and calibration · `a970767` dup narrowing ·
  `8ad7e02` dup scoring · `fb5fe7d` incidents · `5b393e1` delay model · `c175492` cadence and n8n · `1ea2eec` watchdog ·
  `cb49a27` alerts and bottlenecks API · `0b10428` admin UI · `b6b95eb` scenario 3 · `29aa2fd` code-review fixes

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
| **Phase 3: Decision core** | **NEXT** | 501 stubs: `closure-report`, `dispute`, `confirm`; `evidence/dhash.py` and `fcaw/calibrate.py` exist but are not wired |
| **Phase 4: Reach + depth** | NOT STARTED | `api/ivr.py` 501 stub |
| **Phase 5: Polish** | PARTIAL | README metrics table started |

## 3. Tests (Phase 2 gate)
- **Backend:** 401 passed, 1 skipped (`tests/core/policy/test_engine.py`: the district CSV has no non-sensitive category with `auto_resolution_allowed=False`).
- **Frontend:** 8 files, 10 tests passed; `tsc --noEmit` clean.
- **Live (Groq `openai/gpt-oss-120b`, `DEMO_MODE=true`):** scenario 3 PASS: hi+en reports of group g01 → duplicate suggestion
  (FCAW 0.72, judge band) → reviewer links them into INC-00001 (2 distinct citizens) → reminder → reassignment suggestion (officer unchanged)
  → escalation 30 h before the deadline → ledger verifies (39 entries).

## 4. Config
- **`.env` names:** `APP_NAME`, `DOMAIN`, `DATABASE_URL`, `LLM_PROVIDER`, `LLM_MODEL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `HMAC_SECRET`,
  `LANGFUSE_*`, `N8N_WEBHOOK_BASE`, `EMBEDDER`, `DEMO_MODE`, `WATCHDOG_ENABLED`, `LANGFUSE_PUBLIC_TRACES`.
- **Defaults of record:** Groq LLM, BM25 embedder with translate-then-match, numpy KM / logistic regression / dHash; heavy deps optional (`docs/plan.md`, Decisions of record).
- `domain.yaml` now has `duplicates:`, `watchdog:` and `utc_offset_minutes`.
- `.venv` recreated locally with Python 3.11 (`requirements-core.txt`); not tracked.

## 5. Hard rules: where Phase 2 enforces them
- **RULE-1:** sensitive pairs never get a dup review or LLM judge (pattern alert only); escalation stays in the protected department.
- **RULE-4:** `incidents.link` only sets `incident_id`; absorbed incidents are kept, just not listed. Only HUMAN may link (policy engine).
- **RULE-5:** watchdog REMIND / REASSIGN_SUGGESTED / ESCALATE are AI_SYSTEM entries; link, ack, tick and reassign are HUMAN entries. The ledger refuses to record an action whose rows were rolled back.
- **RULE-7:** duplicate scores, delay estimates, bottlenecks and reassignment suggestions carry `label: recommendation`.
- **RULE-8:** the watchdog only suggests; approving a suggestion needs a chosen officer, the jurisdiction + qualification match and supervisor sign-off.
- **RULE-9:** n8n channel accepts only `localhost`/`127.0.0.1`/`n8n` hosts and `webhook-test` paths; otherwise mock outbox.
- **RULE-10:** distinct citizen HMACs over the same-issue fingerprint (current and previous window) or incident.
- **RULE-12:** a failed duplicate judge still sends the pair to a human.

## 6. Metrics (`docs/metrics/`)
- Routing: leave-one-out accuracy 1.00; auditor calibration applied with 909 correct / 12 wrong routes.
- Duplicates: automatic band precision 0.83 / recall 0.98; with the judge band 0.64 / 1.00. All false positives are the deliberate near-misses.
- Delay: mean holdout C-index 0.54. The synthetic history has little learnable signal, so breach risk is blended with FCAW `delay_risk` and only moves checkpoints earlier.

## 7. Known issues / deferred
- Delay C-index is modest on synthetic data; re-run `scripts/train_delay.py` on evaluation data.
- Bottlenecks count history by calendar date; with a demo clock far ahead, history falls out of the 30-day window.
- Reopen flow arrives in Phase 3 (dispute → reopen); the watchdog re-arm helper is ready for it.
