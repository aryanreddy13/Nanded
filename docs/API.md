# Nyaya Setu API

Base URL `http://localhost:8000`. Staff endpoints need `Authorization: Bearer <token>` from `POST /api/auth/login`; without it they return 401. Every human action is written to the ledger as a `HUMAN` entry with the logged-in officer's ID. Roles come from the officer roster (`level >= 2` is a supervisor).

Public: `/health`, categories, departments, history search, intake, TTS, IVR, submit, track (`GET /api/grievances/{id}` and `/why`), confirm, dispute, and ledger `head`/`verify`. Everything else is staff-only.
Every score, summary or reliability value in a response carries `"label": "recommendation"` (RULE-7).

| Method | Path | Status | Notes |
|---|---|---|---|
| GET | `/health` | live | `{status, app, domain, photo_check}` (`photo_check`: the photo model is switched on) |
| POST | `/api/auth/login` | live | `{officer_id, password}` → `{token, officer_id, name, department_id, level}`; token lasts 8 h and is valid for the active domain only; 401 on a wrong login, 429 after 5 failures in 5 min |
| GET | `/api/auth/citizen/config` | live | `{enabled, demo}`: whether citizen login is set up, and whether the demo login is allowed |
| POST | `/api/auth/citizen/demo` | live | `DEMO_MODE` only (else 404): a token for a made-up citizen, without a code |
| POST | `/api/auth/citizen/code` | live | `{phone}` → 202; Twilio texts a code. One per 30 s and 5 per hour for a number (429); 403 when a trial account may not text it |
| POST | `/api/auth/citizen` | live | `{phone, code}` → `{token, expires_at}` (8 h) when Twilio says the code is the one sent; 401 wrong, 410 expired, 429 too many tries, 503 not set up. As `Bearer`, it proves whose complaint it is on submit, confirm, dispute and remind; it never opens staff routes |
| GET | `/api/categories` | live | Category Master rows incl. `sensitive`, `identity_hiding`, `sla_days`, `auto_resolution_allowed` |
| GET | `/api/departments` | live | Departments; placeholder email / webhook IDs omitted (RULE-9) |
| GET | `/api/grievances/history?q=&limit=` | live | Case-insensitive substring search over history `complaint_text`; `limit` default 20, capped at 100 |
| GET | `/api/audit-logs?limit=` | live | Last N ledger entries, oldest first: `{seq, hash, prev_hash, created_at, record}` |
| GET | `/api/audit-logs/verify` | live | `{ok, checked, first_broken_seq}` |
| GET | `/api/audit-logs/head` | live | `{date, hash, seq}` chain head |
| POST | `/api/admin/config/switch?domain=` | live | Reloads `config/<domain>/` (`district` or `college`) + decision core; supervisor only; 400 on unknown domain; ends logins of the previous domain |
| POST | `/api/admin/watchdog/tick` | live | Supervisor only. Runs one SLA watchdog pass (`advance_hours` only in `DEMO_MODE`) |
| POST | `/api/intake/draft` | live | JSON `{session_id, text, language?, draft_id?, lat?, lon?, accuracy_m?}` OR multipart `audio` upload → draft. The position becomes a taluka and is not stored; `text` may be empty when it is all that is new. Words for a danger to life send the emergency alert first (`help`: `{state: sent\|failed\|off, sent_to[], has_location}`) (`place_from_device`, `place_text`, `reply_ref`, `category_suggestion` labelled `recommendation`, loop guard, `emergency` + 108/112 banner, `category_guess` (unsure: the citizen answers yes or no), `category_options` / `taluka_options`, `reply_audio_url`) |
| POST | `/api/intake/photo` | live | Multipart `photo`, `session_id`, `language?`, `draft_id?` → `{status, message, suggestions[], label_kind: "recommendation"}`; status `suggested`, `matches`, `unsure`, `no_match`, `skipped` (confidential draft: the model is not run) or `unavailable`. The draft does not change. The photo is written again without its hidden details (GPS) and held for the officer; dropped after a day if the complaint is never sent |
| POST | `/api/intake/language` | live | `{session_id, language, draft_id?, refs[]}` → `{draft, replies, words, labels}`: the conversation so far in another language, for display only |
| POST | `/api/emergency` | live | `{session_id, draft_id, language?, lat?, lon?, accuracy_m?, name?, phone?}` → `help`; sends the alert, or an update to it; 409 when the draft is not an emergency. At most 4 emails per conversation and service, 30 alerts per hour |
| GET | `/api/tts?text_id=` | live | Lazy MP3 voice-note synthesis for assistant replies (`mr`/`hi`/`en`) |
| POST | `/api/ivr/missed-call` | live | Simulated missed-call IVR callback session, voice intake, and status readout |
| POST | `/api/ivr/callback/{id}/language` | live | Continue the call in `mr`/`hi`/`en`: `refs[]` = `reply_ref`s already shown. Returns the current message and audio, and `replies`, `words` and `labels` to show the call so far in that language |
| POST | `/api/ivr/callback/{id}/turn` | live | One turn of the call (form: `text` or `audio`, `language`, `confirm`, `not_listed`). Returns the reply plus what to choose from: `taluka_options` (`id`, `label`, `group` = district, `also` = other names), `category_options`, `allow_unverified_location`, `category_guess` (an unsure category to answer with yes or no) |
| POST | `/api/grievances` | live | `{draft_id, confirm: true, phone?, allow_unverified_location?}` → 201 `{grievance_id, status, case_token?}`; runs AI pipeline |
| GET | `/api/grievances?status=&limit=` | live | Officer queue (emergency pinned first), `priority_score`, `priority_floor_reason`, `policy_summary`, `confidence` (`recommendation`), `delay.p_miss`, `incident_id`, `possible_duplicates`, `open_alerts` |
| GET | `/api/grievances/{id}` | live | Redacted description. Sensitive cases are hidden except from supervisors and the assigned officer; a supervisor gets the original words. Also `priority` and `priority_score` (null without an officer login), status history, `why` card, officer copilot draft |
| GET | `/api/grievances/{id}/why?lang=mr\|hi\|en` | live | Citizen "Why" card in the chosen language (routing rationale, top precedents, ETA range, labelled `recommendation`) |
| GET | `/api/grievances/{id}/messages` | live | Staff: citizen updates, officer notices and department webhook calls recorded for the case (mock channels) |
| GET | `/api/grievances/{id}/photos` · `/photos/{photo_id}` | live | Staff: the citizen's photos of the problem (`[{id, at}]`, then the JPEG); for sensitive cases, only supervisors and the assigned officer |
| GET | `/api/grievances/{id}/precedents` | live | Staff: up to 5 similar past cases with resolution, outcome and similarity (for sensitive cases, only supervisors and the assigned officer) |
| GET | `/api/grievances/{id}/trace` | live | Staff: `{url}` of the case's masked Langfuse trace, `null` when tracing is off |
| PATCH | `/api/grievances/{id}/assign` | live | HUMAN: `{officer_id, category_id?, note?}`; `category_id` only for a case that has none; jurisdiction + qualification checks (where no officer covers the taluka, a supervisor may choose anyone qualified in the department); settles the case's open review; reassigning needs a supervisor login (`RULE-8`) |
| PATCH | `/api/grievances/{id}/status` | live | HUMAN: `{status, note?}`; illegal transition → 409; closing (`PROVISIONALLY_CLOSED`/`CLOSED`) → 409, use a closure report; `REJECTED` does not exist (422) |
| POST | `/api/work-orders` | live | HUMAN: `{grievance_id, officer_id, instructions}` → 201; `ASSIGNED` → `IN_PROGRESS`; mock email outbox |
| POST | `/api/grievances/{id}/closure-report` | live | HUMAN: the assigned officer's own closure report + evidence upload; SHA-256/dHash reuse + geo/time check + FCAW `closure_risk`; `photo_check` (null when off or sensitive) can add the flags `photo_shows_problem` and `photo_check_failed`, which send it to a senior officer |
| GET | `/api/grievances/{id}/closure-reports` · `/evidence/{evidence_id}` | live | Staff who may read the case: `{waiting, reports[{officer_id, action_text, at, files[]}]}`, then a file. A second report gets 409 while one waits for review, or when its SHA-256 (case, officer, note, photos) was already filed |
| POST | `/api/grievances/{id}/confirm/code` | live | `{phone, case_token?}` → 202 `{needed}`; texts the code that closes the case, only to the number it was filed with (a confidential case: its private code, and any number of the citizen's) |
| POST | `/api/grievances/{id}/confirm` | live | `{phone?, case_token?, otp?, feedback?}` → `CLOSED`, updates officer reliability and emails the final report. 428 when the code is missing, 401 when it is wrong |
| POST | `/api/grievances/{id}/remind` | live | The citizen asks about an open case: message to its officer and an alert; once per 24 h (429), 409 when closed |
| POST | `/api/grievances/{id}/dispute` | live | Citizen dispute of provisional fix → `REOPENED`; `due_at` is the unchanged original deadline, `rework_due_at` the new one. The same rejection again → 409. `GET /api/grievances/{id}` returns both under `deadlines` (`original`, `rework[]`; status `running`, `awaiting`, `met`, `rejected`, `missed`) |
| GET | `/api/review-queue?kind=` | live | Open review items (`sensitive`, `low_confidence`, `supervisor`, `duplicate`, `closure`) |
| POST | `/api/review/{item_id}/decision` | live | HUMAN: `{decision: approve\|reject\|request_info, note?, officer_id?, category_id?}`; approving a case that would be left without an officer → 400; `supervisor`, `reassign` and `closure` items need a supervisor, who cannot approve their own closure; `reject` rejects AI suggestion, never grievance |
| POST | `/api/review/{grievance_id}/ai-suggest` | live | Demo-only (`DEMO_MODE=true`), HUMAN: runs `AgentActionLLM` through policy engine; 403 with `rule_id` when refused |
| GET | `/api/officers/workload` | live | `open` / `max_load` per officer; counts the cases they own and those they have a work order or an open department task for |
| GET | `/api/officers/me/tasks?after=` | live | The logged-in officer's new assignments, work orders and department tasks of the last day: `{latest, tasks[{id, kind, grievance_id, at}]}` |
| GET | `/api/grievances/{id}/assignees?category_id=` | live | Staff: who the case can be given to, least loaded first: `{covered, officers[]}` |
| GET | `/api/grievances/{id}/tasks` | live | Staff who may read the case: `{tasks[], open_mandatory[], ready_to_close, can_plan, departments[]}`; each task with officer, deadline, status, `after`, `waiting_for`, `transfers`, `history` and what the caller `can` do |
| GET | `/api/grievances/{id}/tasks/suggestion` | live | Supervisors: departments with relevance `score` and its `parts` (recommendation), and every kind of work. Creates nothing |
| POST | `/api/grievances/{id}/tasks` | live | HUMAN, supervisors: `{request_id, seen, tasks[{key, category_id, description, department_id?, officer_id?, mandatory?, due_at?, after[]}]}` → 201; `seen` is the number of tasks the caller saw (409 when others were added); a circle → 422 |
| GET | `/api/tasks?mine=&status=&limit=` | live | Staff: tasks of open cases, escalated first |
| GET | `/api/tasks/{task_id}/assignees?department_id=` | live | Staff: officers of that department who may take the task, least loaded first |
| PATCH | `/api/tasks/{task_id}` | live | HUMAN, supervisors: `{request_id, version, reason, officer_id?, description?, mandatory?, due_at?, after?}` |
| POST | `/api/tasks/{task_id}/status` | live | HUMAN: `{request_id, version, status: IN_PROGRESS\|COMPLETED, note?}`; completing needs a note; `COMPLETED` is final; a blocked task → 409 naming what it waits for |
| POST | `/api/tasks/{task_id}/progress` | live | HUMAN: `{request_id, version, note, finding?}`; `finding` is one of the board's `finding_kinds`. Outcome `progress` for a new finding, `noted` for a remark or something already known |
| POST | `/api/tasks/{task_id}/evidence` | live | HUMAN, multipart: `request_id, version, note?, file`; a photo from the spot. `progress` when neither it nor nearly the same picture was used before, otherwise `noted`; not a readable photo → 422 |
| GET | `/api/tasks/{task_id}/evidence/{id}` | live | Staff who may read the task: the photo; else 404 |
| POST | `/api/tasks/{task_id}/transfer` | live | HUMAN: `{request_id, version, to_department_id, officer_id?, reason, findings?, finding?}`; outcome `moved`, or `escalated` when it would close a loop (the task then stays where it is) |
| POST | `/api/tasks/{task_id}/resolve` | live | HUMAN, the designated senior officer: `{request_id, version, department_id, officer_id?, note}` ends an escalation |
| GET | `/api/incidents` | live | Human-linked duplicate incidents with distinct-citizen counts and `priority_score` |
| GET | `/api/alerts` | live | Emergency, SLA watchdog, and pattern alerts; acknowledge via `POST /api/alerts/{id}/ack` |
| GET | `/api/insights/hotspots` | live | H3/taluka hotspot cells (centroids only, sensitive text hidden). Talukas outside the district use the state list's positions; a place with no position has `center: null` |
| GET | `/api/insights/graph` | live | NetworkX Grievance Graph + criticality ranking + permanent-fix brief |
| GET | `/api/insights/silent-zones` | live | Silent Zone Radar + response-time gaps by taluka and language |
| GET | `/api/insights/timelapse` | live | Demo-clock time-lapse frames of history & open cases |
| GET | `/api/insights/bottlenecks` | live | Bottlenecks report (driven by demo clock) |
| GET | `/api/admin/policy` | live | Supervisor: active version, every version, everything that was sent (also refused), supplied updates, cache counts |
| GET | `/api/admin/policy/versions/{n}` | live | Supervisor: one version's categories, local rules and the cases it changed |
| POST | `/api/admin/policy/preview` | live | Supervisor, multipart `version` + 4 `files`, or `supplied` (`V2`, `invalid_V3/<file>`): `{result: valid\|duplicate\|rejected, differences, open_cases, warnings, problems[{file,row,column,message}]}`; changes nothing |
| POST | `/api/admin/policy/apply` | live | Same input. 200 `{result: applied\|duplicate, version, cases_changed}`; 422 `{code: "rejected", problems, active}` with nothing changed |
| POST | `/api/intake/answers` | live | Form answers to a draft's policy questions `{session_id, draft_id, language, answers}` → draft; empty `answers` only asks what is open; 422 `{code: "answers", fields}` |
| POST | `/api/grievances/{id}/answers` | live | The citizen answers what a newer policy asks: `{phone\|case_token, answers}` or the citizen login |

`POST /api/grievances` answers 409 `{code: "questions", questions}` when the policy changed after the draft and needs more. `GET /api/grievances/{id}` has `policy_version`, `department_name` and `questions`, and for officers `answers` and `evidence_mode`.

Every change to a department task carries a `request_id` (the same one sent again does nothing and answers `repeated: true`) and the `version` the caller saw (409 `changed` when somebody was faster). `GET /api/grievances/{id}` returns the citizen's view of the tasks as `departments[]`; a closure report, review approval or confirmation gets 409 while mandatory tasks are open.

## Examples

```text
GET /api/audit-logs/verify
{"ok": true, "checked": 1, "first_broken_seq": null}

POST /api/admin/config/switch?domain=district   (Authorization: Bearer <supervisor token>)
{"domain": "district", "categories": 30}
```

## Verification of repairs, drafts, hotspots and security (Extensions 02, 04, 05, 06)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/api/grievances/{id}/verification` | staff who may read the case, logged-in citizen of the case | Every reported repair with evidence, check, answer and inspections; staff also get `can` (allowed actions) and `inspectors`. The citizen gets no findings, scores, officer or positions |
| POST | same | citizen, `{phone?, case_token?}` | The citizen's view; the proof is not in the address |
| GET | `/api/verification/photo/{kind}/{ref}?until&sig` | holder of the signed link | One photo, for 15 minutes |
| POST | `/api/grievances/{id}/verification/field` | supervisor | `{officer_id, note}`: send somebody who did not do the repair |
| POST | `.../verification/field/{task_id}/outcome` | that inspector | multipart `outcome` (RESOLVED, NOT_RESOLVED, INCONCLUSIVE), `note`, `files` |
| POST | `.../verification/decide` | supervisor | `{decision: approve\|reject\|request_more_evidence, note}` |
| GET | `/api/verification/queue` | supervisor | Reported repairs by what they wait for, and counts per officer |
| GET | `/api/ext06/hotspots`, `/hotspots/{id}`, `/inspections` | staff, own department | Recurring places, possible cause and surroundings, proposed inspections (recommendations) |
| POST | `/api/ext06/inspections/{id}/decide` | supervisor | `{decision: approve\|reject\|request_more_info, note}` |
| GET | `/api/security/events` | supervisor | Suspicious text that was noted |

`POST /api/grievances` accepts `idempotency_key`: the same one sent again answers with the same case.
