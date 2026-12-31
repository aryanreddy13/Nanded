# Nyaya Setu — Environment Configuration Reference

Never commit `.env`, `.env.local`, `.env.voice`, or `.env.whatsapp` files containing real API keys, tokens, or secrets. Use the template placeholders below.

---

## 1. Backend Root Environment (`.env` from `.env.example`)

| Variable | Default / Placeholder | Purpose |
|---|---|---|
| `APP_NAME` | `Nyaya Setu` | Application display title |
| `DOMAIN` | `district` | Active domain config folder (`district` or `college`) |
| `DATABASE_URL` | `sqlite:///./nyaya.db` | SQLite/SQLModel database URI |
| `LLM_PROVIDER` | `groq` | Active LLM backend (`groq`, `gemini`, `openai`, or `fake`) |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Primary model identifier |
| `GROQ_API_KEY` | `<your-groq-api-key>` | Required for live Groq LLM + Groq Whisper STT |
| `GEMINI_API_KEY` | `<your-gemini-api-key>` | Optional Gemini provider key |
| `OPENAI_API_KEY` | `<your-openai-api-key>` | Optional OpenAI provider key |
| `HMAC_SECRET` | `<replace-with-long-random-secret>` | Required non-default HMAC secret for tokens, PII hashes & ledger |
| `LANGFUSE_PUBLIC_KEY` | *(optional)* | Langfuse observability public key |
| `LANGFUSE_SECRET_KEY` | *(optional)* | Langfuse observability secret key |
| `LANGFUSE_HOST` | `https://cloud.langfuse.com` | Langfuse host URL |
| `LANGFUSE_PUBLIC_TRACES` | `false` | Publicly shareable masked trace toggle (demo only) |
| `EMBEDDER` | `bm25` | Case memory similarity (`bm25`, `local`, `hash`, `gemini`, `openai`) |
| `DEMO_MODE` | `false` | Enables demo clock acceleration endpoints for Watchdog testing |
| `WATCHDOG_ENABLED` | `false` | Enables background SLA watchdog thread |
| `FCAW_PROFILE_PATH` | `config/fcaw_profiles.yaml` | FCAW scoring profile YAML path |
| `CORS_ORIGINS` | `["http://localhost:5173","http://127.0.0.1:5173"]` | Allowed frontend origins |
| `REDIS_URL` | *(empty or `redis://localhost:6379/0`)* | Shared Redis cache for EXT 01 policy invalidation & EXT 05 24h drafts |
| `VISION_PROVIDER` | `off` | Optional photo check classifier (`off` or `siglip`) |
| `TWILIO_ACCOUNT_SID` | *(optional)* | Twilio Verify SID for citizen OTP login |
| `TWILIO_AUTH_TOKEN` | *(optional)* | Twilio Verify auth token |
| `TWILIO_VERIFY_SERVICE_SID` | *(optional)* | Twilio Verify service (`VA...`) |
| `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD` | *(optional)* | SMTP email dispatch for closed case reports |
| `RESEND_API_KEY` / `EMERGENCY_FROM` | *(optional)* | Fallback email alert sender (`Resend`) |
| `EMERGENCY_AMBULANCE_EMAIL` / `EMERGENCY_POLICE_EMAIL` | *(optional)* | Target emails for 108/112 emergency alerts |
| `SUPERVISOR_EMAIL` / `OFFICER_EMAIL` / `CASE_REPORT_EMAIL` | *(optional)* | Confidential case and closure report recipients |
| `PAGERDUTY_ROUTING_KEY` | *(optional)* | Events API V2 key for urgent confidential phone escalation |
| `VOICE_STT` | `groq` | Server STT fallback (`groq`, `google`, `whisper`, `fake`) |
| `VOICE_TRANSLATE` | `lib` | Translator (`lib`, `llm`, `fake`) |
| `VOICE_TTS` | `gtts` | Text-to-speech provider (`gtts`, `fake`) |

---

## 2. Frontend Web Portal (`frontend/.env.example`)

| Variable | Default / Example | Purpose |
|---|---|---|
| `VITE_API_BASE` | `http://127.0.0.1:8000` | Base URL for FastAPI backend requests |

---

## 3. Expo Go Mobile App (`mobile/.env.local`)

| Variable | Example | Purpose |
|---|---|---|
| `EXPO_PUBLIC_API_BASE` | `http://<PC-LAN-IP>:8000` | Override backend URL reachable from phone |
| `EXPO_PUBLIC_VOICE_URL` | `https://<voice-service-url>` | Optional public HTTPS URL for live voice integration |

---

## 4. WhatsApp OpenWA Bridge (`whatsapp_integration/.env.whatsapp` from `.env.whatsapp.example`)

| Variable | Default / Placeholder | Purpose |
|---|---|---|
| `OPENWA_BASE_URL` | `http://127.0.0.1:2785` | Local self-hosted OpenWA gateway URL |
| `OPENWA_API_KEY` | `<generated-by-openwa>` | OpenWA session authentication key |
| `OPENWA_SESSION_ID` | `nyaya-setu` | OpenWA WhatsApp session identifier |
| `OPENWA_WEBHOOK_SECRET` | `<hmac-secret>` | Secret for validating signed OpenWA webhook payloads |
| `WA_BACKEND_URL` | `http://127.0.0.1:8000` | Main Nyaya Setu backend API URL |
| `WA_PORTAL_URL` | `http://localhost:5173` | Web portal URL included when non-localhost |
| `WA_HOST` / `WA_PORT` | `127.0.0.1` / `8002` | Bridge HTTP listen host & port |
| `WA_ALLOWED_NUMBERS` | `none` | Comma-separated 10-digit numbers allowed to chat |

---

## 5. Voice Integration Microservice (`voice_integration/.env.voice`)

| Variable | Default | Purpose |
|---|---|---|
| `VOICE_API_KEY` | *(shared key)* | API key authorizing inbound Sarvam/voice agent tool calls |
| `VOICE_BACKEND_URL` | `http://127.0.0.1:8000` | Main Nyaya Setu backend API URL |
| `VOICE_HOST` / `VOICE_PORT` | `127.0.0.1` / `8001` | Voice bridge HTTP listen host & port |
| `VOICE_REDIS_URL` | *(empty or `redis://localhost:6379/0`)* | 24-hour TTL storage for resuming interrupted calls |

---

## 6. Sarvam Outbound Callback Config (`%USERPROFILE%\.nyaya-setu\seva-sathi.json`)

Stored outside the repository in the user's home directory; holds `orgId`, `workspaceId`, `appId`, `apiKey`, `connectionId`, `agentPhoneNumber`, `appVersion`, and `outboundEnabled`. Verify without placing a call via:
```powershell
backend\.venv\Scripts\python.exe scripts\check_callback.py
```
