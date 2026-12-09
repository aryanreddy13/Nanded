# Nyaya Setu API

Base URL `http://localhost:8000`. Human endpoints require the `X-User-Id` header (demo auth; every human action is written to the ledger as a `HUMAN` entry with that user ID).
Every score, summary or reliability value in a response carries `"label": "recommendation"` (RULE-7).

| Method | Path | Status | Notes |
|---|---|---|---|
| GET | `/health` | live | `{status, app, domain}` |
| GET | `/api/categories` | live | Category Master rows incl. `sensitive`, `identity_hiding`, `sla_days`, `auto_resolution_allowed` |
| GET | `/api/departments` | live | Departments; placeholder email / webhook IDs omitted (RULE-9) |
| GET | `/api/grievances/history?q=&limit=` | live | Case-insensitive substring search over history `complaint_text`; `limit` default 20, capped at 100 |
| GET | `/api/audit-logs?limit=` | live | Last N ledger entries, oldest first: `{seq, hash, prev_hash, created_at, record}` |
| GET | `/api/audit-logs/verify` | live | `{ok, checked, first_broken_seq}` |
| GET | `/api/audit-logs/head` | live | `{date, hash, seq}` chain head |
| POST | `/api/admin/config/switch?domain=` | live | Reloads `config/<domain>/` (`district` or `college`) + decision core; needs `X-User-Id`; 400 on unknown domain |
| POST | `/api/admin/watchdog/tick` | live | Runs one SLA watchdog pass (`advance_hours` only in `DEMO_MODE`) |
| POST | `/api/intake/draft` | live | JSON `{session_id, text, language?, draft_id?}` OR multipart `audio` WAV/audio upload → draft (`category_suggestion` labelled `recommendation`, loop guard, `emergency` + 108/112 banner, `category_options` / `taluka_options`, `reply_audio_url`) |
| GET | `/api/tts?text_id=` | live | Lazy MP3 voice-note synthesis for assistant replies (`mr`/`hi`/`en`) |
| POST | `/api/ivr/missed-call` | live | Simulated missed-call IVR callback session, voice intake, and status readout |
| POST | `/api/grievances` | live | `{draft_id, confirm: true, phone?, allow_unverified_location?, allow_human_review?}` → 201 `{grievance_id, status, case_token?}`; runs AI pipeline |
| GET | `/api/grievances?status=&limit=` | live | Officer queue (emergency pinned first), `priority_score`, `priority_floor_reason`, `policy_summary`, `confidence` (`recommendation`) |
| GET | `/api/grievances/{id}` | live | Redacted description (hidden for sensitive cases), `priority_score`, status history, `why` card, officer copilot draft |
| GET | `/api/grievances/{id}/why` | live | Citizen "Why" card (routing rationale, top precedents, ETA range, labelled `recommendation`) |
| PATCH | `/api/grievances/{id}/assign` | live | HUMAN (`X-User-Id`): `{officer_id, approved_by?, note?}`; jurisdiction + qualification checks; `RULE-8` on reassign |
| PATCH | `/api/grievances/{id}/status` | live | HUMAN: `{status, note?}`; illegal transition → 409; `REJECTED` does not exist (422) |
| POST | `/api/work-orders` | live | HUMAN: `{grievance_id, officer_id, instructions}` → 201; `ASSIGNED` → `IN_PROGRESS`; mock email outbox |
| POST | `/api/grievances/{id}/closure-report` | live | HUMAN: officer closure report + evidence upload; SHA-256/dHash reuse + geo/time check + FCAW `closure_risk` |
| POST | `/api/grievances/{id}/confirm` | live | Citizen confirmation of provisional fix → `CLOSED` + officer reliability update |
| POST | `/api/grievances/{id}/dispute` | live | Citizen dispute of provisional fix → `REOPENED` |
| GET | `/api/review-queue?kind=` | live | Open review items (`sensitive`, `low_confidence`, `supervisor`, `duplicate`, `closure`) |
| POST | `/api/review/{item_id}/decision` | live | HUMAN (`X-User-Id`): `{decision: approve\|reject\|request_info, note?, officer_id?}`; `reject` rejects AI suggestion, never grievance |
| POST | `/api/review/{grievance_id}/ai-suggest` | live | Demo-only (`DEMO_MODE=true`), HUMAN (`X-User-Id`): runs `AgentActionLLM` through policy engine; 403 with `rule_id` when refused |
| GET | `/api/officers/workload` | live | Open/max_load and Bayesian reliability per officer |
| GET | `/api/incidents` | live | Human-linked duplicate incidents with distinct-citizen counts and `priority_score` |
| GET | `/api/alerts` | live | Emergency, SLA watchdog, and pattern alerts; acknowledge via `POST /api/alerts/{id}/ack` |
| GET | `/api/insights/hotspots` | live | H3/taluka hotspot cells (centroids only, sensitive text hidden) |
| GET | `/api/insights/graph` | live | NetworkX Grievance Graph + criticality ranking + permanent-fix brief |
| GET | `/api/insights/silent-zones` | live | Silent Zone Radar + response-time gaps by taluka and language |
| GET | `/api/insights/timelapse` | live | Demo-clock time-lapse frames of history & open cases |
| GET | `/api/insights/bottlenecks` | live | Bottlenecks report (driven by demo clock) |

## Examples

```text
GET /api/audit-logs/verify
{"ok": true, "checked": 1, "first_broken_seq": null}

POST /api/admin/config/switch?domain=district   (X-User-Id: D001-O1)
{"domain": "district", "categories": 30}
```
