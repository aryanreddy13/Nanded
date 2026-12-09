# Voice Pipeline (`docs/VOICE.md`)

Nyaya Setu supports Marathi (`mr`), Hindi (`hi`), and English (`en`) voice intake and voice replies via `backend/app/voice/`.

## Architecture
`browser 16 kHz PCM WAV -> SpeechToText (mr-IN/hi-IN/en-IN) -> redact(transcript) -> IntakeAgent (Groq english_text) -> redact(translation) -> TextToSpeech -> reply_audio_b64`

- **Audio format & live transcript:** In Chrome/Edge, the citizen chat uses the browser Web Speech API (`webkitSpeechRecognition` with `mr-IN`/`hi-IN`/`en-IN`, `interimResults=true`) to display words live while speaking and sends the final transcript as text immediately on stop (no upload wait), while also keeping a local 16 kHz PCM WAV `blob:` URL in browser memory for replay. If Web Speech is unavailable or empty, it falls back to uploading the 16 kHz WAV to `POST /api/intake/draft` for server-side `GoogleSTT` (with `ffmpeg` conversion if non-WAV bytes are sent).
  - **Privacy note:** Chrome's Web Speech API (`webkitSpeechRecognition`) also sends audio to Google servers.
  - **Installing ffmpeg on Windows (optional, only for non-WAV uploads):**
    ```powershell
    winget install Gyan.FFmpeg
    ```
- **Async TTS & Latency:** `POST /api/intake/draft` returns the transcript + draft immediately with `reply_audio_url: /api/tts?text_id=...` and per-stage `latency_ms` (`stt`, `llm`); the custom audio player loads `/api/tts` lazily (`tts_ms` logged without content).
- **Language codes:** `config/language_codes.json` maps `mr` → `mr-IN`, `hi` → `hi-IN`, `en` → `en-IN` for Google STT.
- **Translation:** `IntakeAgent` asks the configured LLM (Groq) for `english_text` first; `translate` (MyMemory, daily limit) is used only as a fallback if `english_text` is empty.
- **Privacy (RULE-6):** Raw audio is processed in memory and never persisted to disk, DB, or Langfuse traces. Transcripts and translations are redacted before any LLM call.
- **Fallback (RULE-12):** If STT fails (`VoiceError`), the endpoint returns a polite prompt asking the citizen to type rather than raising a 500 or taking an automatic action.

## Providers & Privacy Trade-offs
Configured via environment variables (`VOICE_STT`, `VOICE_TRANSLATE`, `VOICE_TTS`):

| Stage | Default Provider | External Endpoint | Local / Privacy-Preserving Alternative |
|---|---|---|---|
| **STT** (`VOICE_STT`) | `groq` (`whisper-large-v3-turbo`, `GoogleSTT` secondary) | Sends fallback audio to Groq / Google | `whisper` (`faster-whisper`, local CPU/GPU) or AI4Bharat IndicConformer |
| **Translate** (`VOICE_TRANSLATE`) | `lib` (`translate` package, fallback only) | Sends text to MyMemory API | `llm` (configured `LLMProvider`, e.g. Groq `english_text`) or AI4Bharat IndicTrans2 |
| **TTS** (`VOICE_TTS`) | `gtts` (`gTTS`) | Sends reply text to Google TTS | Indic-TTS / Coqui / Piper local TTS |
| **Tests** | `fake` (`FakeSTT`, `FakeTranslator`, `FakeTTS`) | None (hermetic) | — |
