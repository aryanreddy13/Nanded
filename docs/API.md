# Nyaya Setu API

Base URL `http://localhost:8000`. Staff endpoints need `Authorization: Bearer <token>` from `POST /api/auth/login`; without it they return 401. Every human action is written to the ledger as a `HUMAN` entry with the logged-in account's ID. An account is a department or the supervisor (`level >= 2`).

Public: `/health`, categories, departments, history search, intake, TTS, IVR, submit, track (`GET /api/grievances/{id}` and `/why`), confirm, dispute, and ledger `head`/`verify`. Everything else is staff-only.
Every score, summary or reliability value in a response carries `"label": "recommendation"` (RULE-7).

| Method | Path | Status | Notes |
|---|---|---|---|
| GET | `/health` | live | `{status, app, domain, photo_check}` (`photo_check`: the photo model is switched on) |
| POST | `/api/auth/login` | live | `{officer_id, password}` → `{token, officer_id, name, department_id, level}`; token lasts 8 h and is valid for the active domain only; 401 on a wrong login, 429 after 5 failures in 5 min |
| GET | `/api/accounts` | live | The accounts that can log in: `[{account_id, login_id, name, supervisor}]`. `login_id` is what a person types; `login` takes the `account_id` as `officer_id` |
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
| GET | `/voice/callback/info` | live | `enabled` (Call Me Now is set up) and `whatsapp` (number or null) |
| POST | `/voice/callback/request` | live | Citizen login. `phone`, `consent: true`. Sarvam calls this phone. Returns `state: requested`, `attempt_id`, `retry_after_s`. Refusals carry `detail.reason`: 401 `login`, 403 `not_yours`, 409 `active`, 429 `cooldown`/`limit`, 503 `off`/`store`, 502 `refused`/`unreachable`/`uncertain` with `sarvam_status` |
| GET | `/voice/callback/mine` | live | Citizen login. The latest call: `requested`, then what Sarvam reports (`connected`, `completed`, `no_answer`, `busy`, `failed`), up to a minute late |
| POST | `/api/intake/match` | live | Which of these unfinished drafts (each with its session) the citizen's words mean; nothing is stored or changed |
| POST | `/voice/recovery/continue` (by describing the problem), `check`, `send-code`, `verify`, `resume`, `discard` (by code) | live | Voice service (:8001), `X-API-Key`. Continue an interrupted call. Bodies and replies: `docs/sarvam_recovery_setup.md` |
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
| PATCH | `/api/grievances/{id}/assign` | live | Supervisor: `{department_id, category_id?, note?, secondary?[{category_id, department_id, description, after_primary}]}`: the department that owns the case and those that help; settles the open review (`RULE-8`) |
| PATCH | `/api/grievances/{id}/status` | live | HUMAN: `{status, note?}`; illegal transition → 409; closing (`PROVISIONALLY_CLOSED`/`CLOSED`) → 409, use a closure report; `REJECTED` does not exist (422) |
| POST | `/api/work-orders` | live | HUMAN, supervisor only: `{grievance_id, instructions, officer_id?}` → 201. An instruction to the department that has the case, or to one with an open task in it (`officer_id`); the status and the owner do not change; mock email outbox |
| POST | `/api/grievances/{id}/closure-report` | live | HUMAN: the assigned officer's own closure report + evidence upload; SHA-256/dHash reuse + geo/time check + FCAW `closure_risk`; `photo_check` (null when off or sensitive) can add the flags `photo_shows_problem` and `photo_check_failed`, which send it to a senior officer. With `closure.approval: citizen` (the setting in both domains) every report goes to the citizen at once (`PROVISIONALLY_CLOSED`) and what the checks found is only noted; a senior officer sees it first when the citizen left no contact or the policy wants a review. `supervisor` keeps the earlier order |
| GET | `/api/grievances/{id}/closure-reports` · `/evidence/{evidence_id}` | live | Staff who may read the case: `{waiting, reports[{officer_id, action_text, at, files[]}]}`, then a file. A second report gets 409 while one waits for review, or when its SHA-256 (case, officer, note, photos) was already filed |
| POST | `/api/grievances/{id}/confirm/code` | live | `{phone, case_token?}` → 202 `{needed}`; texts the code that closes the case, only to the number it was filed with (a confidential case: its private code, and any number of the citizen's) |
| POST | `/api/grievances/{id}/confirm` | live | `{phone?, case_token?, otp?, feedback?}` → `CLOSED`, emails the final report. 428 when the code is missing, 401 when it is wrong |
| POST | `/api/grievances/{id}/remind` | live | The citizen asks about an open case: message to its officer and an alert; once per 24 h (429), 409 when closed |
| POST | `/api/grievances/{id}/dispute` | live | Citizen dispute of provisional fix → `REOPENED`; `due_at` is the unchanged original deadline, `rework_due_at` the new one. The same rejection again → 409. `GET /api/grievances/{id}` returns both under `deadlines` (`original`, `rework[]`; status `running`, `awaiting`, `met`, `rejected`, `missed`) |
| GET | `/api/review-queue?kind=` | live | Open review items (`sensitive`, `low_confidence`, `supervisor`, `duplicate`, `closure`) |
| POST | `/api/review/{item_id}/decision` | live | HUMAN: `{decision: approve\|reject\|request_info, note?, officer_id?, category_id?}`; approving a case that would be left without an officer → 400; `supervisor`, `reassign` and `closure` items need a supervisor, who cannot approve their own closure; `reject` rejects AI suggestion, never grievance |
| POST | `/api/review/{grievance_id}/ai-suggest` | live | Demo-only (`DEMO_MODE=true`), HUMAN: runs `AgentActionLLM` through policy engine; 403 with `rule_id` when refused |
| GET | `/api/officers/workload` | live | `open` / `max_load` per officer; counts the cases they own and those they have a work order or an open department task for |
| GET | `/api/officers/me/tasks?after=` | live | What is new for the logged-in department in the last day: cases, instructions, department tasks, and what citizens added, asked urgently or reminded of: `{latest, tasks[{id, kind, grievance_id, at}]}` |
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
| POST | `/api/schemes/suggest` | live | After a complaint: the one scheme that may fit `{session_id, draft_id}` → `{scheme: null \| {id, name, benefit, questions, label_kind}}`; none for emergencies; in a sensitive category only by the citizen's own words |
| POST | `/api/schemes/check` | live | `{session_id, draft_id, scheme_id, answers}` → `{result: likely \| check \| unlikely, reasons, tips, documents, apply, link, phone}`; 422 `{code: "answers", fields}`; answers are not stored or logged |
| POST | `/api/grievances/{id}/answers` | live | The citizen answers what a newer policy asks: `{phone\|case_token, answers}` or the citizen login |

`POST /api/grievances` answers 409 `{code: "questions", questions}` when the policy changed after the draft and needs more. `GET /api/grievances/{id}` has `policy_version`, `department_name` and `questions`, and for officers `answers` and `evidence_mode`.

Every change to a department task carries a `request_id` (the same one sent again does nothing and answers `repeated: true`) and the `version` the caller saw (409 `changed` when somebody was faster). `GET /api/grievances/{id}` returns the citizen's view of the tasks as `departments[]`; a closure report, review approval or confirmation gets 409 while mandatory tasks are open.

## Departments: accept, transfer, assess

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/grievances/{id}/accept` | the department that has the case | Takes the case; pressing twice does nothing more |
| POST | `/api/grievances/{id}/transfer` | same | `{department_id, category_id?, reason}` (5 letters or more) → `{state: done\|asked, why}`; `asked`: the supervisor decides (going back, too many transfers, confidential) |
| GET | `/api/grievances/{id}/places` | staff who may read the case | Departments it could go to, with the kinds of problems of each |
| GET | `/api/unidentified` | supervisor | Uncategorised Complaints: cause, best three departments with reasons, answers of the departments, time left of the 24 hours |
| POST | `/api/grievances/{id}/assessments` | supervisor | `{department_ids[], question}`: ask several departments at once |
| POST | `/api/grievances/{id}/assessments/answer` | an asked department | `{verdict: owner\|part\|not_ours, finding, evidence, action, after[]}` |
| GET | `/api/assessments` | a department | What it was asked |
| POST | `/api/grievances/{id}/ask-citizen` · `/{question}/answer` | supervisor · the citizen | One question to the citizen and the answer |
| GET | `/api/learning/proposals` | supervisor | Proposed changes from corrected decisions; nothing counts before it is accepted |

`GET /api/grievances/{id}` has `handover` for staff: `waiting`, `final`, `ranking[]` (points and reasons, a recommendation).

## The same problem again, and many citizens with one problem

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/intake/same` | the owner of the draft | `{session_id, draft_id, phone?, language?, lat?, lon?, answer?}` → `{match, emergency_banner, choice?}`. `match` is null or `{kind: mine\|area, sure, grievance_id, people, problem, place, department, due_at, choices[], text, say, ask_number}`. `answer` is what a caller said; `choice` is `same`, `help`, `different` or null |
| POST | `/api/grievances/{id}/join` | a citizen | `{phone?, language?, draft_id?, session_id?, text?}` → 201 `{joined, first, people, text}`; again → 200 with `joined: false` |
| POST | `/api/grievances/{id}/help` | a citizen, also without a number | An urgent case of their own beside the main case: `{grievance_id, main_case_id, new, banner, text}` |
| POST | `/api/grievances/{id}/updates` | the citizens of the case | `{kind: details\|urgent, reason?, text}` → `{urgent, why, emergency, reply_by, banner}`; `reason`: `danger`, `worse`, `near_site`, `other` |
| POST | `/api/grievances/{id}/updates/{update}/reply` | the department | `{text}`: the answer to the citizen |
| POST | `/api/grievances/{id}/still` | a follower, once the work is reported | "Still a problem at my place": a linked case of their own |
| GET, POST | `/api/area-incidents` · `/{id}/end` | supervisor starts and ends | `{grievance_id, title, radius_m}` |
| POST | `/api/area-incidents/near` | public | `{lat?, lon?, taluka?, language}` → announced incidents nearby; the position is not stored |

`people` is in every list and in the case, null for a confidential one. `GET /api/grievances?sort=people` puts the most reported first, below cases that need personal help. `my_role` is `first` or `follower` for a citizen who is logged in. `/confirm`, `/confirm/code`, `/confirm/verify` and `/dispute` answer a follower with 403 `first_citizen_only`. `POST /api/grievances` takes `different: true` when the citizen said that it is another problem.

## Examples

```text
GET /api/audit-logs/verify
{"ok": true, "checked": 1, "first_broken_seq": null}

POST /api/admin/config/switch?domain=district   (Authorization: Bearer <supervisor token>)
{"domain": "district", "categories": 30}
```

## Checks after a submission, and the first answer

`POST /api/grievances` answers as soon as the complaint is saved, normally with status `SUBMITTED`; read the case again for the department. `GET /api/grievances/{gid}` has:

- `processing` (officers only): five entries `{kind, state, attempts, queued_at, started_at, finished_at, error, result}`; `kind`: `classification`, `priority`, `location`, `duplicates`, `assignment`; `state`: `queued`, `running`, `done`, `failed`. `error` is the kind of error only. `result` is null for who may not read the case.
- `first_response`: `{due_at, responded_at, status}` with `waiting`, `answered`, `answered_late`, `missed`; null for cases from before this rule.
- `policy_changes`: what each policy update changed (department, deadline, new questions), old and new.

`POST /api/grievances/{gid}/processing/{kind}/retry` (supervisor): make a failed check again. 409 unless it failed.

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

## Priority, reopening and escalation (Extension 07)

| Call | Who | What |
|---|---|---|
| `GET /api/escalations?bucket=&department=&taluka=&severity=&priority=&officer=&level=` | supervisor | Open cases by priority with counts, current officer and level, deadline, filters. `bucket`: `critical`, `high`, `overdue`, `disputed`, `escalated`, `human` |
| `GET /api/escalations/trends?days=7..180` | supervisor | Average score and missed deadlines per Indian calendar day |
| `GET /api/grievances/{id}/escalation` | supervisor | Owners, levels, every deadline, events, score and its whole history |
| `POST /api/grievances/{id}/priority` | supervisor | `{points, reason, evidence}`: the only way a score goes down |
| `GET /api/grievances/{id}` | citizen | `stage`: level in plain words, expected date, times. No score, no figures about officers |

**Priority score** (0 to 100): the sum of eight parts, each 0 to 100, times its weight in `adaptive_priority.weights` of `config/<domain>/domain.yaml`.
The weights are expert-defined starting values, not scientifically validated.

| Part | Weight | How it is worked out |
|---|---|---|
| Missed deadlines | 25% | 12, 30, 55, 80 points for 1, 2, 3, 4 and more missed deadlines, plus up to 20 for how long one has been over |
| Severity | 20% | Severity of the category, as in the routing score |
| Public impact | 15% | 60% distinct affected citizens, 40% a vulnerable place; 100 in an emergency |
| Disputes | 10% | 60 for the first, 100 from the second |
| Recurrence | 10% | Separate earlier incidents of the same problem in the same place; 3 give 100 |
| Hotspot | 10% | What Extension 06 calls the place |
| Dependency delay | 5% | Share of the case's department tasks that are blocked, escalated or late |
| Earlier escalations | 5% | Levels already climbed, of those there are |

From 25 Medium, from 50 High, from 75 Critical. The priority of a case is the highest of: this level, the category's own priority,
the priority it had, and Critical for an emergency or when a person has to step in. A score never falls by itself, also not when a new
deadline is set. Every calculation is stored with its parts, weights, previous score, reason and time (`priorityentry`) and logged in the ledger.

**Escalation** (`core/escalation.py`). Triggers: a citizen's dispute, the original deadline, the rework deadline, the supervisor's
deadline, the senior officer's deadline. Each has a key; the database accepts a key once per case, so two servers or a repeated pass
cannot escalate twice. A trigger moves the case up exactly one level, to an officer of the same department, taluka and qualification,
with `escalation_hours` of the active policy, or else `escalation.supervisor_hours` / `senior_hours`. A later deadline that passes while
the case is already raised is recorded and does not move it again. Above the highest level nobody is invented: the case is marked for
human intervention and `escalation.authority` is told once. No model takes part (rule `RULE-ESCALATE`). The original deadline and
the submission time never change.

## The map of departments (Taluka Head)

How it is drawn: `frontend/src/utils/orbits.ts` puts the orbits in different planes (flat, upright, diagonal); `frontend/src/components/space.ts` draws it in 3D (Three.js, loaded only for this map). While no record connects two departments, the map shows **sample data** from `frontend/src/utils/sampleMap.ts`, labelled as made up; it exists only on the screen, and "Your records" switches to the real answer below.

| Call | What |
|---|---|
| `GET /api/taluka/map?taluka=&days=` | All departments with score and orbit, and the links between them |
| `GET /api/taluka/links/{type~A~B}?taluka=&days=` | What stands behind one link |
| `GET /api/taluka/departments/{id}?taluka=&days=` | What stands behind one department |

Only officers named in `taluka_heads` of `config/<domain>/domain.yaml` may call these, for their own talukas; everybody else, other
supervisors included, gets 403. `days` is one of `taluka_map.windows`.

**Connectivity score** = 0.30 involvement + 0.25 shared problems + 0.25 dependencies + 0.20 hand-offs. Each factor is a share of the
department's *own* work, so a busy department does not score higher for being busy:
`points = min(100, 100 x share / full_share)`, with `full_share` 0.5: half of the work gives full points.

| Factor | Counted | Of |
|---|---|---|
| Involvement | separate incidents in which another department had a task | the department's separate incidents |
| Shared problems | separate incidents in a shown shared-problem link | the department's separate incidents |
| Dependencies | tasks that wait for, or are awaited by, another department (solved: half) | its tasks, and its incidents that have no tasks |
| Hand-offs | tasks handed to or from another department | its tasks, and its incidents that have no tasks |

75 and more: inner orbit; 40 to under 75: middle; below: outer. With fewer than `min_incidents` (3) incidents there is no score, and the
department stands on the outer orbit with that said. Several reports of one incident count once. Confidential cases are left out, only their
number is given.

| Link | Line | Comes from |
|---|---|---|
| `dependency` | solid, with arrow | task dependencies (Extension 03) |
| `joint` | dashed | tasks of several departments in one case |
| `shared` | dashed | incidents linked by a person, or at least 2 within 7 days at one place whose work belongs together |
| `handoff` | dashed, with arrow | at least 2 task transfers |
| `resource` | dashed | verified connections between assets, inspections by another department |
| `history` | dotted | at least 2 pairs of closed cases, one after the other at the same place; never part of the score |

The answer is kept in memory until the ledger or the number of cases changes, at most 60 seconds. The database stays the only source.

## Anonymous citizens

`anonymous: true` in `POST /api/grievances` keeps the citizen's details from the officers: the words as typed (names after a cue such as "my name is", numbers and addresses are masked) and the exact position and time of their photos. The problem, the place by name and the photos stay visible, and the case still belongs to the citizen's login. `POST /api/grievances/{id}/details-request` (`{reason}`, a supervisor or whoever works on the case) shows them to that one officer from then on. Each officer has to ask for themselves; the reason is in the case's history, where the citizen reads it, and in the audit log. The final report by email never holds the details.

## Who sees what

| | Supervisor | Department |
|---|---|---|
| Overview | Figures of all cases, map of departments (Taluka Heads), priority grievances, recent activity | Figures and recent activity of the own work |
| Cases and tasks (`GET /api/grievances`, `/api/tasks`) | All | Cases they answer for, have a department task in or an open work order for (`backend/app/core/own_work.py`) |
| Priority & escalation, Uncategorised Complaints | Yes | 403 |
| Hotspots, alerts, review, map and the rest | Yes | Not in the menu |
| Give work away | Assign to any department | Transfer the own case with a reason |

## From complaint to final report

1. A complaint is registered and goes straight to the recommended department, or to the supervisor when nothing is clear or a person must decide.
2. The department **accepts** it (`/accept`) or transfers it (`/transfer`).
3. The department does the work.
4. The department submits the final report (`/closure-report`). It goes straight to the citizen; no inspection comes first.
5. The citizen verifies their phone: `/confirm/code` texts a code, `/confirm/verify` checks it and gives a pass (`verified`) for this one case and 30 minutes. Only with it can they approve the work (`/confirm`, the case is closed) or refuse it (`/dispute`, the case is reopened one level up); without it both answer 428. A server without login codes (no Twilio) asks for none.
6. After the approval the full report, with the citizen's answer, goes by email to `SUPERVISOR_EMAIL`, `OFFICER_EMAIL` and `CASE_REPORT_EMAIL` (Gmail or Resend; three tries, then an alert `report_failed`, and again after a restart), and the supervisor gets a notice (`final_report`) in the mock channel.

If the citizen does not answer within `dispute_window_hours`, or left no way to be asked, a supervisor decides after an inspection: silence never closes a case.
