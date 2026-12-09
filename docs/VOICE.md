# Voice Pipeline (`docs/VOICE.md`)

Nyaya Setu supports Marathi (`mr`), Hindi (`hi`), and English (`en`) voice intake and voice replies via `backend/app/voice/`.

## Architecture
`browser 16 kHz PCM WAV -> SpeechToText (mr-IN/hi-IN/en-IN) -> redact(transcript) -> IntakeAgent (Groq english_text) -> redact(translation) -> TextToSpeech -> reply_audio_b64`

- **Audio format:** The citizen chat records 16 kHz mono 16-bit PCM WAV directly in the browser (`frontend/src/utils/wavRecorder.ts`) so `SpeechRecognition` accepts it without transcoding. If non-WAV audio (such as `webm/opus`) is uploaded via API, `GoogleSTT` converts it using `ffmpeg` if installed, or fails cleanly with `VoiceError` (asking the citizen to type, never crashing).
  - **Installing ffmpeg on Windows (optional, only for non-WAV uploads):**
    ```powershell
    winget install Gyan.FFmpeg
    ```
- **Language codes:** `config/language_codes.json` maps `mr` → `mr-IN`, `hi` → `hi-IN`, `en` → `en-IN` for Google STT.
- **Translation:** `IntakeAgent` asks the configured LLM (Groq) for `english_text` first; `translate` (MyMemory, daily limit) is used only as a fallback if `english_text` is empty.
- **Privacy (RULE-6):** Raw audio is processed in memory and never persisted to disk, DB, or Langfuse traces. Transcripts and translations are redacted before any LLM call.
- **Fallback (RULE-12):** If STT fails (`VoiceError`), the endpoint returns a polite prompt asking the citizen to type rather than raising a 500 or taking an automatic action.

## Providers & Privacy Trade-offs
Configured via environment variables (`VOICE_STT`, `VOICE_TRANSLATE`, `VOICE_TTS`):

| Stage | Default Provider | External Endpoint | Local / Privacy-Preserving Alternative |
|---|---|---|---|
| **STT** (`VOICE_STT`) | `google` (`SpeechRecognition` `recognize_google`) | Sends audio to Google Web Speech API | `whisper` (`faster-whisper`, local CPU/GPU) or AI4Bharat IndicConformer |
| **Translate** (`VOICE_TRANSLATE`) | `lib` (`translate` package, fallback only) | Sends text to MyMemory API | `llm` (configured `LLMProvider`, e.g. Groq `english_text`) or AI4Bharat IndicTrans2 |
| **TTS** (`VOICE_TTS`) | `gtts` (`gTTS`) | Sends reply text to Google TTS | Indic-TTS / Coqui / Piper local TTS |
| **Tests** | `fake` (`FakeSTT`, `FakeTranslator`, `FakeTTS`) | None (hermetic) | — |
