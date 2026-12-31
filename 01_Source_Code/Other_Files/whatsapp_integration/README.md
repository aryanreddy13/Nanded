# Nyaya Setu on WhatsApp

A small service beside the backend. Citizens write to a WhatsApp number that is linked to a self-hosted
[OpenWA](https://github.com/rmyndharis/OpenWA) gateway. This service holds the menu; everything about complaints is decided by the
existing backend, over HTTP.

```
WhatsApp <-> OpenWA (../OpenWA, :2785) -> signed webhook -> this service (127.0.0.1:8002) -> backend (:8000)
```

## Set up

OpenWA 0.43.1, Node 22.19 or newer, `ffmpeg` on the PATH (voice notes). Commands from the project folder.

1. In `../OpenWA`, copy `.env.minimal` to `.env` with `AUTO_START_SESSIONS=true`, `ENGINE_TYPE=whatsapp-web.js`, `PORT=2785`,
   `SSRF_ALLOWED_HOSTS=127.0.0.1,localhost`, `RESOLVE_LID_TO_PHONE=true`, `WEBHOOK_TIMEOUT=10000`, `STORAGE_TYPE=local`,
   `STORAGE_LOCAL_PATH=./data/media` and `BIND_HOST=127.0.0.1` (only this PC reaches the gateway).
2. There: `npm ci && npm run build:all`, then `npm run start:prod`. On Windows without Visual Studio `npm ci` stops at
   `better-sqlite3`, although it brings a ready-made file. Then: `npm ci --ignore-scripts`, `npm run postinstall`,
   `node node_modules/puppeteer/install.mjs`, `npm run build:all`.
   **The first start prints the full API key in its window.** Do not share or record that window.
3. `backend/.venv/Scripts/python whatsapp_integration/setup_openwa.py` (Linux, macOS: `backend/.venv/bin/python`). It makes the session
   `nyaya-setu`, a signed webhook and `whatsapp_integration/.env.whatsapp`. Safe to run again.
4. Put the numbers that may use the service into `WA_ALLOWED_NUMBERS=` in that file, 10 digits each, with commas between.
5. `backend/.venv/Scripts/uvicorn whatsapp_integration.main:app --host 127.0.0.1 --port 8002`. Restart it after every change of the file.
6. Open http://localhost:2785 and scan the QR code with the phone's WhatsApp app: *Linked devices > Link a device*.

Health: http://127.0.0.1:8002/wa/health (`/` answers 404 on purpose). Tests, without network and without WhatsApp:
`backend/.venv/Scripts/python -m pytest whatsapp_integration/tests -q`

## Who is answered

Nobody, until numbers are added: `WA_ALLOWED_NUMBERS=none` is the default, and there is no word for "everybody". Own messages, groups,
channels, broadcasts and status posts are never answered, so test from a second phone, not from the linked one.

## What it does

`1` register (text, voice note, photo, location) · `2` track, or just send `NS-000123` · `3` ask Sevak · `4` language · `0` or `cancel`.
English, Marathi, Hindi and Hinglish; Hinglish goes to the backend as `en`. Nothing is filed without a YES, and a second YES after a lost
answer files nothing twice. A confidential case gives its private code once, in a message of its own.

Danger words are answered at once with 112 and 108. Inside a complaint or a question the backend may then **alert the emergency
contacts by itself**, exactly as on the website. Do not try such words on the live server.

## What is kept

- `.superpowers/wa_sessions.json`: a keyed hash of the chat, the language, the step and the draft's id, for 24 hours. No number, no words
  of a complaint, no place, no private code.
- A location sent before the complaint waits in memory for 10 minutes. Voice notes and photos are never written to disk here.
- Logs hold steps and status codes only.
- The number goes to the backend when a complaint is filed, which keeps a keyed hash of it, and nothing for confidential cases.
- **OpenWA itself** stores the messages of the linked account in `../OpenWA/data`, by default for ever (`MESSAGE_RETENTION_DAYS=0`),
  also personal chats and private codes. Link a separate number and set a limit there.

OpenWA is not an official WhatsApp product. WhatsApp can restrict or block a number that is used this way.
