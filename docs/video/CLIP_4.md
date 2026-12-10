# CLIP 4 — The System Chases the Officer (30 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 4
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URL:** `http://127.0.0.1:5173/admin`

## Voiceover (2–3 sentences)
> Before an SLA deadline is missed, Nyaya Setu computes an estimated resolution window, breach probability, and staged checkpoints for every open case. When we advance the demo clock, the 75% workload check flags an overloaded officer and queues a reassignment suggestion requiring supervisor sign-off, after which a further advance fires the pre-breach escalation alert across mock notification channels. Opening the case drawer reveals the complete chronological trail of every reminder, supervisor approval, and escalation logged to the ledger.

## Click Script & Timing (30 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:07 (7 s) | `http://127.0.0.1:5173/admin` -> `NS-000037` | Select `D001-O3 · Vijay Deshmukh (Demo)` in **Login as (demo login)** and click `NS-000037` (74% SLA case). Pause 1.5 s. | Case drawer shows **ETA range**, **P(miss)** (`RECOMMENDATION`), **Watchdog checkpoints (50% / 75% / pre-breach)** (`50% Remind Fired`, `75% Workload check Next`, `Pre-breach (90%) Next`), and `Reminders sent: 1`. | `Predicts delay before it happens` |
| 2 | 0:07 – 0:16 (9 s) | Sidebar **Settings** -> **Review** -> **Login as** | Close drawer -> **Settings** -> click **Advance clock +6 h** (pause 1.5 s) -> click **Review**. Inspect `NS-000037` (`REASSIGN`, `requires supervisor`, `Reassign` disabled for L1 officer). Switch **Login as (demo login)** to `D001-O1 · Ganesh Kulkarni (Demo)` and click **Reassign**. Pause 1.5 s. | Supervisor approval recorded (`approve recorded for item ...`); case reassigned from `D001-O3` to `D001-O1`. | `Reminds, suggests reassignment` |
| 3 | 0:16 – 0:23 (7 s) | Sidebar **Settings** -> **Alerts** | Click **Settings** -> click **+1 day** (`+24 h`, pushing case to ~1 h left before breach) -> click **Alerts**. Pause 1.5 s. | **Alerts** shows risk-tiered contact cadence (`Critical`: IVR + Supervisor SMS every 30 min; `High`: IVR + WhatsApp; `Medium`: WhatsApp 2x/day; `Low`: Email daily digest; `All mock channels / n8n test webhooks (RULE-9)`) plus `NS-000037` pre-breach `ESCALATION` alert. | `Escalates before the deadline` |
| 4 | 0:23 – 0:30 (7 s) | Sidebar **Queue** -> `NS-000037` drawer | Click **Queue** -> click `NS-000037` -> scroll drawer to **Timeline** and **Ledger entries**. Pause 1.5 s. | Timeline lists every mock `IVR`/`WHATSAPP` reminder, `75%` workload check, supervisor reassignment, mock escalation email, `ALERT:ESCALATION`, and ledger entries. | `Full accountability trail` |

## Deliverables
- Screenshots: `docs/video/shots/clip4_1_drawer_checkpoints.png`, `docs/video/shots/clip4_2_review_needs_supervisor.png`, `docs/video/shots/clip4_3_supervisor_approved.png`, `docs/video/shots/clip4_4_alerts_escalation_cadence.png`, `docs/video/shots/clip4_5_drawer_timeline_trail.png`
- Recording: `docs/video/rec/clip4.webm`
