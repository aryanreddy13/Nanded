# CLIP 7 — From Complaints to Causes (25 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 7
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URL:** `http://127.0.0.1:5173/admin?tab=root_causes`

## Voiceover (2–3 sentences)
> Rather than treating recurring complaints one by one, the Grievance Dependency Graph links individual tickets and incidents to shared infrastructure assets, making `Drain D-04 (Lahan)` the largest Critical root-cause node (`0.88`) across three departments and generating a permanent-fix brief for its 9 affected citizens. On the GIS Hotspot Map, priority-coloured H3 centroids aggregate activity without ever exposing citizen GPS, while the weekly time-lapse traces evolving hotspots across the district. Finally, Silent Zone Radar compares live activity against historical baselines to flag quiet talukas like `Naigaon` (`0` live vs `3.89` expected) for proactive outreach.

## Click Script & Timing (25 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:10 (10 s) | `http://127.0.0.1:5173/admin?tab=root_causes` | Wait ~0.8 s as dependency graph animates in -> click largest node **Drain D-04 (Lahan)**. Pause 2 s. | Side panel shows `Drain D-04 (Lahan)` Criticality `0.88 (Critical)`, `9 distinct citizens`, `Departments: D003, D004, D019`, FCAW `root_cause` bars, `Linked Cases (9)`, and `# Permanent Fix Brief`. | `9 complaints, 1 broken drain` · `Fix the cause, not the ticket` |
| 2 | 0:10 – 0:19 (9 s) | Sidebar **Map** -> **History Time-Lapse Play** | Click **Map**. Pause 1.5 s on H3 priority-coloured centroids (`Centroids only`), then click **Play** on Time-Lapse and let run for 5 s. Click **Pause**. | Red/orange/amber/green centroid polygons render over Nanded District (sensitive cases aggregated at taluka level); time-lapse slider advances weekly buckets (`2024-W01 …`). | `Fix the cause, not the ticket` |
| 3 | 0:19 – 0:25 (6 s) | Sidebar **Silent zones** | Click **Silent zones**. Pause 2 s. | `Naigaon` card highlighted as **`FLAGGED FOR OUTREACH`** (`0 observed vs 3.89 expected (ratio 0)`) contrasted with active neighbouring talukas. | `Who is not complaining?` |

## Deliverables
- Screenshots: `docs/video/shots/clip7_1_root_causes_drain_d04.png`, `docs/video/shots/clip7_2_map_timelapse.png`, `docs/video/shots/clip7_3_silent_zone_naigaon.png`
- Recording: `docs/video/rec/clip7.webm`
