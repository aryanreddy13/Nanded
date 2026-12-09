# Nyaya Setu API

Base URL `http://localhost:8000`. Human endpoints require the `X-User-Id` header (demo auth; every
human action is written to the ledger as a `HUMAN` entry with that user ID).
Every score, summary or reliability value in a response carries `"label": "recommendation"` (RULE-7).

| Method | Path | Phase | Status |
|---|---|---|---|
| GET | `/health` | 0 | live: `{status, app, domain}` |
| GET | `/api/categories` | 0 | live: Category Master rows incl. `sensitive`, `identity_hiding`, `sla_days`, `auto_resolution_allowed` |
| GET | `/api/departments` | 0 | live: departments; placeholder email / webhook IDs omitted (RULE-9) |
| GET | `/api/grievances/history?q=&limit=` | 0 | live: case-insensitive substring search over history `complaint_text`; `limit` default 20, capped at 100 |
| GET | `/api/audit-logs?limit=` | 0 | live: last N ledger entries, oldest first: `{seq, hash, prev_hash, created_at, record}` |
| GET | `/api/audit-logs/verify` | 0 | live: `{ok, checked, first_broken_seq}` |
| POST | `/api/admin/config/switch?domain=` | 0 | live: reloads the named domain from `config/<domain>/`; needs `X-User-Id`; 400 on unknown/invalid name |
| POST | `/api/intake/draft` | 1 | live: `{session_id, text(1..5000), language?, draft_id?}` → draft (category suggestion labelled `recommendation`, missing details, follow-up in citizen's language). LLM sees redacted text only; LLM down → `review_hint: llm_unavailable` |
| POST | `/api/grievances` | 1 | live: `{draft_id, confirm: true, phone?}` → 201 `{grievance_id, status, case_token?}`; 400 without literal `confirm: true`, 409 if incomplete/already submitted. Runs the AI pipeline (policy_guard → case_memory → router → auditor → dispatch). Phone stored only as HMAC; none for identity-hiding categories; `case_token` returned once for shielded cases |
| GET | `/api/grievances/{id}` | 1 | live: redacted description (hidden entirely for sensitive cases), `priority_score.label = recommendation`, status history |
| PATCH | `/api/grievances/{id}/assign` | 1 | live, HUMAN (`X-User-Id`): `{officer_id, approved_by?, note?}`; officer must match department + jurisdiction + qualification (400); changing officer is REASSIGN → 403 `RULE-8` without `approved_by` when configured |
| PATCH | `/api/grievances/{id}/status` | 1 | live, HUMAN: `{status, note?}`; illegal transition → 409; `REJECTED` does not exist (422) |
| POST | `/api/work-orders` | 1 | live, HUMAN: `{grievance_id, officer_id, instructions}` → 201; ASSIGNED → IN_PROGRESS; mock email to officer (redacted outbox) |
| GET | `/api/review-queue?kind=` | 1 | live: open items (`sensitive`, `low_confidence`, `supervisor`, …) |
| POST | `/api/review/{item_id}/decision` | 1 | live, HUMAN: `{decision: approve\|reject\|request_info, note?, officer_id?}`; approve applies the proposed route (or `officer_id`); for `sensitive` sets ASSIGNED in the shield department; `reject` rejects the AI suggestion, never the grievance; 409 if already decided |
| POST | `/api/review/{grievance_id}/ai-suggest` | 1 | live only with `DEMO_MODE=true` (else 404), HUMAN (`X-User-Id`), demo-only: runs an `AgentActionLLM` proposal through the policy engine; executes nothing; logs AI_SYSTEM `REFUSED`/`ALLOWED_AS_SUGGESTION`; 403 with `rule_id` when refused |
| GET | `/api/officers/workload` | 1 | live: open/max_load per officer |
| GET | `/api/audit-logs/head` | 1 | live: `{date, hash, seq}` chain head |
| GET | `/api/grievances?status=| GET | `/api/incidents` | 2 | 501 |limit=` | 1 | live: officer queue with `policy_reason` and auditor `confidence` (label `recommendation`) |
| GET | `/api/incidents` | 2 | 501 |
| GET | `/api/alerts` | 2 | 501 |
| GET | `/api/insights/*` | 2 | 501 |
| POST | `/api/grievances/{id}/closure-report` | 3 | 501 |
| POST | `/api/grievances/{id}/dispute` | 3 | 501 |
| POST | `/api/grievances/{id}/confirm` | 3 | 501 |
| POST | `/api/ivr/missed-call` | 4 | 501 |

Human endpoints require `X-User-Id` (demo auth only, not real authentication). Every human action writes a `HUMAN` ledger entry; every AI step an `AI_SYSTEM` entry.

Unimplemented routes return `501 {"detail": "not implemented", "phase": N}`.

## Examples

```
GET /api/audit-logs/verify
{"ok": true, "checked": 1, "first_broken_seq": null}

POST /api/admin/config/switch?domain=district   (X-User-Id: admin1)
{"domain": "district", "categories": 30}
```
