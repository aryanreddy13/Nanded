# CLIP 8 — Trust and Scale (20 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 8
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URLs:** `http://127.0.0.1:5173/admin?tab=ledger`, `https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614`, `http://127.0.0.1:5173/admin`, `http://127.0.0.1:5173/citizen`

## Voiceover (2–3 sentences)
> Every AI decision in Nyaya Setu is sealed in a SHA-256 hash-chained audit ledger that anyone can verify in one click, while public Langfuse traces capture every agent span per grievance with phone numbers, names, and exact GPS stripped before export. With the same zero-hardcoding engine, switching the sidebar toggle from District to College swaps categories, departments, and officers live from CSV config so a hostel mess complaint routes directly to the Mess department (`D102`).

## Click Script & Timing (20 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:05 (5 s) | `http://127.0.0.1:5173/admin?tab=ledger` | Show truncated chain head hash (`0a45e1dda7d8408c…76f1e8`) -> click **Verify chain**. Pause 1.5 s. | Green verification banner: `Chain intact (74 entries checked)`. | `Tamper-evident audit trail` |
| 2 | 0:05 – 0:12 (7 s) | `https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614` | Open the public Langfuse trace (`NS-000001`), inspect left span tree (`intake`, `policy_guard`, `case_memory`, `router`, `auditor`, `dispatch`, `watchdog`), then zoom onto the Input/Output panel. Pause 1.5 s. | Only masked fields appear (`grievance_id: NS-000001`, `CATEGORY_SUGGESTED`, redacted `summary`); zero phone, name, or exact GPS. | `Traceable, privacy-safe` |
| 3 | 0:12 – 0:20 (8 s) | `http://127.0.0.1:5173/admin` -> `http://127.0.0.1:5173/citizen` | Click sidebar **College** toggle -> switch to `/citizen` (`English`), submit `"Mess food quality is poor and unhygienic in North Hostel dining hall."` -> click **Confirm and submit**. Pause 1.5 s. | Officer console switches to **`Domain: College`** (`D101-O1` roster loaded); citizen ticket registers as **`NS-000073`**, **`Assigned`**, `Department: Mess` (`D102`), ETA `2026-12-13 to 2026-12-14`. | `Same engine: district or college` |

## End Card (for final 3 s slate)
- **Project:** Nyaya Setu — Proactive, Auditable Multilingual Grievance Redressal (HackFusion 4.0)
- **GitHub:** https://github.com/aryanreddy13/Nanded
- **Public Langfuse Traces (Masked):**
  - Scenario 1 (`NS-000001`): https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614
  - Shield Mode (`NS-000002`): https://cloud.langfuse.com/trace/45b6182f434c0f4779f08aa861e70c80
  - Duplicate & Watchdog (`NS-000003` / `NS-000004`): https://cloud.langfuse.com/trace/8f25ea8732f81b6ad1f36a3eb3ccf445
  - Closure Dispute (`NS-000005`): https://cloud.langfuse.com/trace/267b8ebf84a62a103e4c9098aec0d2a4
- **Team:** Built for **HackFusion 4.0** by the **Nyaya Setu** team.

## Deliverables
- Screenshots: `docs/video/shots/clip8_1_ledger_verified.png`, `docs/video/shots/clip8_2_langfuse_trace.png`, `docs/video/shots/clip8_2b_langfuse_zoom_redacted.png`, `docs/video/shots/clip8_3_college_switch.png`, `docs/video/shots/clip8_4_college_mess_complaint.png`
- Recording: `docs/video/rec/clip8.webm`
