# CLIP 3 — Officer Console & Incidents (35 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 3
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URL:** `http://127.0.0.1:5173/admin`

## Voiceover (2–3 sentences)
> A Sanitation supervisor logs into the Officer Console, seeing live KPIs and the grievance queue where every AI summary, sentiment, and confidence score is labelled as a recommendation with plain-language policy gates. In the Review tab, a Hindi and an English complaint about Drain D-04 in Lahan appear side by side with FCAW duplicate bars, waiting for human approval before linking. Once approved, both citizens keep their own ticket IDs and histories, while their incident group automatically raises the priority based on distinct affected citizens.

## Click Script & Timing (35 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:06 (6 s) | `http://127.0.0.1:5173/admin` | Select `D003-O1 · Jyoti Gaikwad (Demo)` in **Login as (demo login)**. Pause 2 s on the 6 KPI cards. | Top KPI strip shows Open cases, At-risk SLA, Review items, Open incidents, Emergency flags, Verified closure. | `Every AI decision explained` |
| 2 | 0:06 – 0:14 (8 s) | Queue table | Hover/point across AI summary, Sentiment, Confidence (`RECOMMENDATION`), Policy gate, and SLA countdown. Click **details** on a row to expand. Pause 1.5 s. | Plain-language policy gate expands to show exact rule ID (`ALLOW` / `RULE-1`) and auditor summary. | `Every AI decision explained` |
| 3 | 0:14 – 0:24 (10 s) | Sidebar **Review** -> **Link to incident** | Click **Review**. Inspect the pending Hindi (`NS-000016`) + English (`NS-000017`) Drain D-04 Lahan duplicate pair and its FCAW bars (`semantic`, `geo`, `time`, `0.88 Critical Recommendation`). Click **Link to incident**. Pause 1.5 s. | Approval recorded (`approve recorded for item ...`); suggestion disappears from open review queue. | `AI suggests, officer confirms` |
| 4 | 0:24 – 0:35 (11 s) | Sidebar **Incidents** -> `NS-000017` | Click **Incidents** -> locate `INC-00005` (`2 distinct citizens · D003`) showing both `NS-000016` and `NS-000017`. Click `NS-000017`. Pause 2 s. | Drawer opens for `NS-000017`: priority bumped from `MEDIUM` to `HIGH (0.63)`, timeline records incident link, both ticket IDs preserved. | `One incident, every citizen still updated` · `Priority by people affected` |

## Deliverables
- Screenshots: `docs/video/shots/clip3_1_kpis_login.png`, `docs/video/shots/clip3_2_queue_details.png`, `docs/video/shots/clip3_3_review_dup_bars.png`, `docs/video/shots/clip3_4_incidents_linked.png`, `docs/video/shots/clip3_5_case_priority_bumped.png`
- Recording: `docs/video/rec/clip3.webm`
