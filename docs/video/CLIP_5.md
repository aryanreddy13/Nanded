# CLIP 5 — No Proof, No Closure (35 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 5
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URLs:** `http://127.0.0.1:5173/admin`, `http://127.0.0.1:5173/track`, `http://127.0.0.1:5173/admin?tab=review`
**Demo inputs:** Officer `D001-O2 · Mahesh Gaikwad (Demo)`, photo `docs/video/assets/clip5_manhole_gps.jpg` (EXIF GPS `19.17937, 77.3184`), synthetic phones `9000000052` (`NS-000052`) & `9000000053` (`NS-000053`). *(Note: `officer_reliability` is withheld from all UI screens.)*

## Voiceover (2–3 sentences)
> Routine closures must be backed by field proof: when an officer submits a repair note and EXIF GPS photo on `NS-000052`, FCAW scores closure risk as Low (`0.08`) and moves the case to provisional close until the citizen confirms "Is it fixed?" on the tracking portal. By contrast, when a closure is filed just ten minutes after assignment with a photo 16 kilometres away (`NS-000053`), high-risk signals (`geo_mismatch`, fast closure, and reused-evidence checks) hold the case open in senior review while keeping officer reliability hidden. If the citizen disputes that closure, Nyaya Setu automatically reopens the case to the same officer with bumped priority.

## Click Script & Timing (35 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:11 (11 s) | `http://127.0.0.1:5173/admin` -> `NS-000052` | Select `D001-O2 · Mahesh Gaikwad (Demo)`. Open `NS-000052` -> enter closure note (`Replaced broken manhole cover...`), attach `docs/video/assets/clip5_manhole_gps.jpg`, click **Submit closure report**. Pause 1.5 s. | Drawer shows `Outcome: PROVISIONALLY_CLOSED`, `GPS: EXIF`, `ALLOW`, and **Closure risk `0.08 Low Recommendation`** FCAW bars (`withheld` reliability never shown). | `Low risk: provisional close + citizen confirm` |
| 2 | 0:11 – 0:19 (8 s) | `http://127.0.0.1:5173/track` -> `NS-000052` | Enter `NS-000052`, click **Track** (show **Is it fixed?** card, pause 1 s). Enter phone `9000000052`, click **Confirm resolved**. Pause 1.5 s. | Status updates to **`CLOSED`**, timeline records `CLOSED (CITIZEN)`, confirmation `Confirmed: CLOSED` displays. | `Low risk: provisional close + citizen confirm` |
| 3 | 0:19 – 0:27 (8 s) | `http://127.0.0.1:5173/admin?tab=review` -> `NS-000053` | Locate `CLOSURE NS-000053`. Pause 1.5 s. | Card shows `geo_mismatch: 16.02 km away`, `fast closure (ratio 0.001)`, `reused-evidence check: clear (0 matches)`, `Stays open (IN_PROGRESS)`, and **Closure risk `0.78 High Recommendation`** with 1 internal signal withheld (no officer reliability on screen). | `High risk: human verification` |
| 4 | 0:27 – 0:35 (8 s) | `http://127.0.0.1:5173/track` -> `NS-000053` | Enter `NS-000053`, click **Track**. Enter phone `9000000053` and dispute reason (`Road shoulder trench is still open near school gate`), click **Dispute / Reopen**. Pause 1.5 s. | Status jumps to **`REOPENED`** (`Disputed: REOPENED`), assigned to same `Officer D001-O5`, and priority bumped to **`Priority CRITICAL`**. | `Citizen disputes -> reopens automatically` |

## Deliverables
- Photo asset: `docs/video/assets/clip5_manhole_gps.jpg`
- Screenshots: `docs/video/shots/clip5_1_low_risk_closure.png`, `docs/video/shots/clip5_2_citizen_is_it_fixed.png`, `docs/video/shots/clip5_3_citizen_confirmed_closed.png`, `docs/video/shots/clip5_4_suspicious_closure_review.png`, `docs/video/shots/clip5_5_citizen_dispute_reopened.png`
- Recording: `docs/video/rec/clip5.webm`
