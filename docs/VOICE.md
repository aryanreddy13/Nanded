# Voice Pipeline (`docs/VOICE.md`)

Nyaya Setu supports Marathi (`mr`), Hindi (`hi`), and English (`en`) voice intake and voice replies via `backend/app/voice/`.

## Architecture
`audio upload -> SpeechToText -> redact(transcript) -> IntakeAgent (draft + english_text) -> redact(translation) -> TextToSpeech -> reply_audio_b64`

- **Privacy (RULE-6):** Raw audio is processed in memory and never persisted to disk, DB, or Langfuse traces. Transcripts and translations are redacted before any LLM call.
- **Fallback (RULE-12):** If STT fails (`VoiceError`), the endpoint returns a polite prompt asking the citizen to type rather than raising a 500 or taking an automatic action.

## Providers & Privacy Trade-offs
Configured via environment variables (`VOICE_STT`, `VOICE_TRANSLATE`, `VOICE_TTS`):

| Stage | Default Provider | External Endpoint | Local / Privacy-Preserving Alternative |
|---|---|---|---|
| **STT** (`VOICE_STT`) | `google` (`SpeechRecognition` `recognize_google`) | Sends audio to Google Web Speech API | `whisper` (`faster-whisper`, local CPU/GPU) or AI4Bharat IndicConformer |
| **Translate** (`VOICE_TRANSLATE`) | `lib` (`translate` package) | Sends text to MyMemory API | `llm` (self-hosted/configured `LLMProvider`) or AI4Bharat IndicTrans2 |
| **TTS** (`VOICE_TTS`) | `gtts` (`gTTS`) | Sends reply text to Google TTS | Indic-TTS / Coqui / Piper local TTS |
| **Tests** | `fake` (`FakeSTT`, `FakeTranslator`, `FakeTTS`) | None (hermetic) | — |
