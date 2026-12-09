# Nyaya Setu — Live Demo Script (3–5 Minutes)

**Pre-flight:**
```powershell
# Terminal 1: Backend with DEMO_MODE=true in .env
cd backend; .venv\Scripts\uvicorn app.main:app --reload
# Terminal 2: Frontend
cd frontend; npm run dev
```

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
2. **Admin Console (`/admin`):** Show **GIS Hotspot Map** (H3 centroids, sensitive cases taluka-only), **Root-Cause Graph** + permanent-fix brief, **Silent Zone Radar**, **History Time-Lapse**, and **Domain Switch (`district` ↔ `college`)** loading 15 college categories (Ragging/ICC/Mental Health shielded).
