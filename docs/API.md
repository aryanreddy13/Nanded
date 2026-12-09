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
| POST | `/api/intake/draft` | 1 | 501 |
| POST | `/api/grievances` | 1 | 501 |
| GET | `/api/grievances/{id}` | 1 | 501 |
| PATCH | `/api/grievances/{id}/assign` | 1 | 501 |
| PATCH | `/api/grievances/{id}/status` | 1 | 501 |
| POST | `/api/work-orders` | 1 | 501 |
| GET | `/api/review-queue` | 1 | 501 |
| POST | `/api/review/{item_id}/decision` | 1 | 501 |
| GET | `/api/incidents` | 2 | 501 |
| GET | `/api/alerts` | 2 | 501 |
| GET | `/api/insights/*` | 2 | 501 |
| POST | `/api/grievances/{id}/closure-report` | 3 | 501 |
| POST | `/api/grievances/{id}/dispute` | 3 | 501 |
| POST | `/api/grievances/{id}/confirm` | 3 | 501 |
| POST | `/api/ivr/missed-call` | 4 | 501 |

Unimplemented routes return `501 {"detail": "not implemented", "phase": N}`.

## Examples

```
GET /api/audit-logs/verify
{"ok": true, "checked": 1, "first_broken_seq": null}

POST /api/admin/config/switch?domain=district   (X-User-Id: admin1)
{"domain": "district", "categories": 30}
```
