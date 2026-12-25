# Nyaya Setu — Live Demo Script (3–5 Minutes)

**Pre-flight (one-command reset + launch):**
```powershell
powershell -File scripts/reset_demo.ps1
```
*(Or manually: `uvicorn app.main:app --reload` in `backend/` with `DEMO_MODE=true` + `npm run dev` in `frontend/`.)*

The reset script prints the officer password. Log in at `/admin` as `D001-O1` (district supervisor) or `D101-O1` (college supervisor). For the `scripts/demo.py` commands below, first set it in the same terminal: `$env:OFFICER_PASSWORD = "<password>"`.

**Public Langfuse Traces (masked):**
- Scenario 1 (`NS-000001`): https://cloud.langfuse.com/trace/06d530ebe02279d1556f6958be3ed614
- Scenario 2 (`NS-000002`): https://cloud.langfuse.com/trace/45b6182f434c0f4779f08aa861e70c80
- Scenario 3 (`NS-000003` / `NS-000004`): https://cloud.langfuse.com/trace/8f25ea8732f81b6ad1f36a3eb3ccf445 · https://cloud.langfuse.com/trace/a412f3d472b94684b2109b2a983ebd56
- Scenario 4 (`NS-000005`): https://cloud.langfuse.com/trace/267b8ebf84a62a103e4c9098aec0d2a4

---

## 1. Mandatory Scenario 1: Multilingual Voice / Text Intake → Auto-Resolved (60s)
1. Open `http://localhost:5173/citizen`, switch language pill to **मराठी** (or speak via the **Mic** button, which records 16 kHz PCM WAV).
2. Submit: *"आमच्या रस्त्यावर खूप मोठे खड्डे पडले आहेत, लोहा तालुका बस स्टँडजवळ."*
3. Show the **Draft Card**: category (`C001 Roads / Potholes`, badged `recommendation`), taluka (`Loha`), and audio reply. Click **Confirm and submit**.
4. Open **Track a complaint** (`NS-000001`), showing the **Why this routing?** card (reason, ETA window, top precedents).
5. In `scripts/demo.py --scenario 1`, show officer closure with valid photo evidence → low `closure_risk` → `PROVISIONALLY_CLOSED` → citizen confirms → `CLOSED`.

## 2. Mandatory Scenario 2: Sensitive Case & Shield Mode (45s)
1. In Citizen Chat, submit a women-safety complaint (or run `python scripts/demo.py --scenario 2`).
2. Highlight:
   - **Shield Mode** banner & one-time private `case_token`.
   - Status locked to `HUMAN_REVIEW` and protected department (`D017`).
   - Public/admin dashboard hides complaint text (`[SENSITIVE_CASE_TEXT_HIDDEN]`).
   - Attempting an AI `"close"` proposal (`POST /api/review/{id}/ai-suggest`) is refused with **403 `RULE-1`** and logged in the hash-chained ledger.

## 3. Mandatory Scenario 3: Cross-Language Duplicates + Watchdog Escalation (60s)
1. Run `python scripts/demo.py --scenario 3 --accelerate 21600`.
2. Show Hindi and English complaints about the same water/road issue matched via `english_text` + H3 ring-1 → **Review Queue** duplicate suggestion (never auto-merged, `RULE-4`).
3. Approve the link as a human reviewer → `INC-00001` created with `distinct_citizens = 2`.
4. Watchdog ticks with accelerated demo clock → 50% reminder → 75% reassignment suggestion (`RULE-8`) → escalation alert before SLA breach.

## 4. Bonus: Suspicious Closure, Dispute & College Switch (60s)
1. **Scenario 4 (`--scenario 4`):** Officer submits fast closure with photo 16 km away → High `closure_risk` → senior officer review; citizen disputes → `REOPENED` with priority bump; click **Verify chain** in `/admin` (`ok: true`).
2. **Admin Console (`/admin`):** Show **GIS Hotspot Map** (H3 centroids, sensitive cases taluka-only), **Root-Cause Graph** + permanent-fix brief, **Silent Zone Radar**, **History Time-Lapse**, and **Domain Switch (`district` ↔ `college`)** (supervisor only; log in again as `D101-O1`) loading 15 college categories (Ragging/ICC/Mental Health shielded).
