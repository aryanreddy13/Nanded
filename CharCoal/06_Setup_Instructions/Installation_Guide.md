# Nyaya Setu — Installation & Run Guide

**Team CharCoal | HackFusion 4.0**

> **Nyaya Setu Info Booklet & Demo Video:** https://drive.google.com/drive/folders/1x2IXzQirIxQ0aUSLU24g_qPHR21GaBFM?usp=sharing

---

## 1. Prerequisites

- **Python:** `3.11+`
- **Node.js & npm:** `22.19+` (required for Vite frontend, Expo mobile, and optional OpenWA bridge)
- **ffmpeg:** Installed and available on `PATH` (for non-Chrome audio transcoding and WhatsApp voice notes)
- **Optional Redis:** Local Redis server (or Docker `redis:7-alpine`) for 24-hour draft recovery & cross-worker policy cache invalidation. Without Redis, the app falls back to per-process caching while SQLite remains the source of truth.

---

## 2. Core Application Setup (Backend + Web Frontend)

Run all commands from the repository root (`c:\Projects\Nanded` or the unpacked source workspace where `backend/`, `frontend/`, `config/`, and `data/` sit side-by-side).

### Step 1 — Configure `.env`
```powershell
copy .env.example .env
```
Edit `.env` and set at minimum:
- `HMAC_SECRET` (any long random non-default string)
- `GROQ_API_KEY` (required when `LLM_PROVIDER=groq`; offline tests use `fake`)

See `Environment_Configuration.md` for all optional Twilio, Email, PagerDuty, Langfuse, and Voice flags.

### Step 2 — Install Backend Dependencies & Set Officer Passwords
```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-core.txt
.venv\Scripts\python -m app.set_password --all
```
Optional extras:
- Server voice fallbacks: `.venv\Scripts\python -m pip install gTTS SpeechRecognition translate`
- Local photo checks (optional ~1 GB): `.venv\Scripts\python -m pip install -r requirements-vision.txt` and `..\scripts\get_vision_model.py`

### Step 3 — Start the FastAPI Backend (`:8000`)
```powershell
cd backend
.venv\Scripts\uvicorn app.main:app --reload
```
On first launch on an empty database, the backend seeds `nyaya.db` automatically from `data/district/` and builds the BM25 similarity index. Verify health at `http://127.0.0.1:8000/health`.

### Step 4 — Install & Start the Web Frontend (`:5173`)
```powershell
cd frontend
npm install
npm run dev
```
Open:
- **Citizen Portal:** `http://localhost:5173` (`/citizen`, `/track`, `/call`)
- **Officer & Supervisor Workspace:** `http://localhost:5173/admin`

### Quick One-Command Reset & Launch (Windows)
```powershell
powershell -File scripts/reset_demo.ps1
```

---

## 3. Verifying the Solar System Multi-Department Animation

1. Ensure the backend (`:8000`) and frontend (`:5173`) are running.
2. Seed the minimal multi-department interconnection test plans (`NS-000014` & `NS-000054`) if running on a freshly seeded DB:
   ```powershell
   $env:OFFICER_PASSWORD="<your-officer-password>"
   backend\.venv\Scripts\python.exe ..\04_Test_Cases\Sample_Test_Data\seed_solar_interconnection.py
   ```
3. Open `http://localhost:5173/admin` and log in as **`D001`** (`SUPERVISOR`, Taluka Head).
4. In **Overview → How the departments work together**, click **Your records** to inspect live dependency (`dependency`) and joint (`joint`) arcs linking Water Supply (`D002`), Electricity (`D005`), Public Works (`D001`), Sewer Maintenance Cell (`D023`), and Road Inspection Cell (`D021`).

---

## 4. Optional Services (Mobile, Voice Bridge, WhatsApp, Docker)

### Expo Go Mobile App (`mobile/`)
Phone and PC must share Wi-Fi (or use tunnel mode).
```powershell
cd backend
.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000
```
In another terminal:
```powershell
cd mobile
npm install
npx expo start
```
Set `EXPO_PUBLIC_API_BASE` if pointing to a custom backend URL.

### Dedicated Voice Integration Service (`voice_integration/`, `:8001`)
```powershell
backend\.venv\Scripts\uvicorn voice_integration.main:app --host 127.0.0.1 --port 8001
```

### WhatsApp Gateway via OpenWA (`whatsapp_integration/`, `:8002` + `:2785`)
1. Run self-hosted OpenWA `0.43.1` on `127.0.0.1:2785`.
2. Run `backend\.venv\Scripts\python.exe whatsapp_integration\setup_openwa.py` to generate `.env.whatsapp` and register the signed webhook.
3. Add permitted 10-digit test numbers to `WA_ALLOWED_NUMBERS` in `whatsapp_integration/.env.whatsapp`.
4. Start the bridge: `backend\.venv\Scripts\uvicorn whatsapp_integration.main:app --host 127.0.0.1 --port 8002`.
5. Scan the QR code at `http://localhost:2785`.

### Docker Compose (`:8000` + Redis)
```powershell
docker compose up -d
docker compose exec api python -m app.set_password --all
```

---

## 5. Running Automated Test Suites (Offline / Hermetic)

```powershell
# Backend (129 pytest modules)
cd backend; .venv\Scripts\python -m pytest -q

# Frontend Web UI (56 vitest files)
cd frontend; npm test -- --run

# Mobile App (14 jest files)
cd mobile; npm test

# WhatsApp & Voice Bridges (9 pytest modules)
backend\.venv\Scripts\python -m pytest whatsapp_integration/tests voice_integration/tests -q
```
