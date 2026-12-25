# Nyaya Setu API

Base URL `http://localhost:8000`. Staff endpoints need `Authorization: Bearer <token>` from `POST /api/auth/login`; without it they return 401. Every human action is written to the ledger as a `HUMAN` entry with the logged-in officer's ID. Roles come from the officer roster (`level >= 2` is a supervisor).

Public: `/health`, categories, departments, history search, intake, TTS, IVR, submit, track (`GET /api/grievances/{id}` and `/why`), confirm, dispute, and ledger `head`/`verify`. Everything else is staff-only.
Every score, summary or reliability value in a response carries `"label": "recommendation"` (RULE-7).

| Method | Path | Status | Notes |
|---|---|---|---|
| GET | `/health` | live | `{status, app, domain, photo_check}` (`photo_check`: the photo model is switched on) |
| POST | `/api/auth/login` | live | `{officer_id, password}` → `{token, officer_id, name, department_id, level}`; token lasts 8 h and is valid for the active domain only; 401 on a wrong login, 429 after 5 failures in 5 min |
| GET | `/api/categories` | live | Category Master rows incl. `sensitive`, `identity_hiding`, `sla_days`, `auto_resolution_allowed` |
| GET | `/api/departments` | live | Departments; placeholder email / webhook IDs omitted (RULE-9) |
| GET | `/api/grievances/history?q=&limit=` | live | Case-insensitive substring search over history `complaint_text`; `limit` default 20, capped at 100 |
| GET | `/api/audit-logs?limit=` | live | Last N ledger entries, oldest first: `{seq, hash, prev_hash, created_at, record}` |
| GET | `/api/audit-logs/verify` | live | `{ok, checked, first_broken_seq}` |
| GET | `/api/audit-logs/head` | live | `{date, hash, seq}` chain head |
| POST | `/api/admin/config/switch?domain=` | live | Reloads `config/<domain>/` (`district` or `college`) + decision core; supervisor only; 400 on unknown domain; ends logins of the previous domain |
| POST | `/api/admin/watchdog/tick` | live | Supervisor only. Runs one SLA watchdog pass (`advance_hours` only in `DEMO_MODE`) |
| POST | `/api/intake/draft` | live | JSON `{session_id, text, language?, draft_id?}` OR multipart `audio` WAV/audio upload → draft (`category_suggestion` labelled `recommendation`, loop guard, `emergency` + 108/112 banner, `category_options` / `taluka_options`, `reply_audio_url`) |
| POST | `/api/intake/photo` | live | Multipart `photo`, `session_id`, `language?`, `draft_id?` → `{status, message, suggestions[], label_kind: "recommendation"}`; status `suggested`, `matches`, `unsure`, `no_match`, `skipped` (Shield Mode draft) or `unavailable`. The photo is not stored and the draft does not change |
| GET | `/api/tts?text_id=` | live | Lazy MP3 voice-note synthesis for assistant replies (`mr`/`hi`/`en`) |
| POST | `/api/ivr/missed-call` | live | Simulated missed-call IVR callback session, voice intake, and status readout |
| POST | `/api/grievances` | live | `{draft_id, confirm: true, phone?, allow_unverified_location?, allow_human_review?}` → 201 `{grievance_id, status, case_token?}`; runs AI pipeline |
| GET | `/api/grievances?status=&limit=` | live | Officer queue (emergency pinned first), `priority_score`, `priority_floor_reason`, `policy_summary`, `confidence` (`recommendation`) |
| GET | `/api/grievances/{id}` | live | Redacted description (hidden for sensitive cases), `priority_score`, status history, `why` card, officer copilot draft |
| GET | `/api/grievances/{id}/why?lang=mr\|hi\|en` | live | Citizen "Why" card in the chosen language (routing rationale, top precedents, ETA range, labelled `recommendation`) |
| PATCH | `/api/grievances/{id}/assign` | live | HUMAN: `{officer_id, note?}`; jurisdiction + qualification checks; reassigning needs a supervisor login (`RULE-8`) |
| PATCH | `/api/grievances/{id}/status` | live | HUMAN: `{status, note?}`; illegal transition → 409; closing (`PROVISIONALLY_CLOSED`/`CLOSED`) → 409, use a closure report; `REJECTED` does not exist (422) |
| POST | `/api/work-orders` | live | HUMAN: `{grievance_id, officer_id, instructions}` → 201; `ASSIGNED` → `IN_PROGRESS`; mock email outbox |
| POST | `/api/grievances/{id}/closure-report` | live | HUMAN: the assigned officer's own closure report + evidence upload; SHA-256/dHash reuse + geo/time check + FCAW `closure_risk`; `photo_check` (null when off or sensitive) can add the flags `photo_shows_problem` and `photo_check_failed`, which send it to a senior officer |
| POST | `/api/grievances/{id}/confirm` | live | Citizen confirmation of provisional fix → `CLOSED` + officer reliability update |
| POST | `/api/grievances/{id}/dispute` | live | Citizen dispute of provisional fix → `REOPENED` |
| GET | `/api/review-queue?kind=` | live | Open review items (`sensitive`, `low_confidence`, `supervisor`, `duplicate`, `closure`) |
| POST | `/api/review/{item_id}/decision` | live | HUMAN: `{decision: approve\|reject\|request_info, note?, officer_id?}`; `supervisor`, `reassign` and `closure` items need a supervisor, who cannot approve their own closure; `reject` rejects AI suggestion, never grievance |
| POST | `/api/review/{grievance_id}/ai-suggest` | live | Demo-only (`DEMO_MODE=true`), HUMAN: runs `AgentActionLLM` through policy engine; 403 with `rule_id` when refused |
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

POST /api/admin/config/switch?domain=district   (Authorization: Bearer <supervisor token>)
{"domain": "district", "categories": 30}
```
