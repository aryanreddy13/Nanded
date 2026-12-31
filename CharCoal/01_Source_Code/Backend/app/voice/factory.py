"""Voice provider bundle and Settings-driven factory."""
from dataclasses import dataclass

from app.voice.base import SpeechToText, TextToSpeech, Translator
from app.voice.fake import FakeSTT, FakeTTS, FakeTranslator
from app.voice.stt import GoogleSTT, GroqWhisperSTT, WhisperSTT
from app.voice.translate import LLMTranslator, LibTranslator
from app.voice.tts import GTTSProvider


@dataclass
class VoiceBundle:
    stt: SpeechToText
    translator: Translator
    tts: TextToSpeech


def get_voice_bundle(settings, llm=None) -> VoiceBundle:
    stt_name = getattr(settings, "voice_stt", "google").lower()
    tr_name = getattr(settings, "voice_translate", "lib").lower()
    tts_name = getattr(settings, "voice_tts", "gtts").lower()

    if stt_name == "fake":
        stt: SpeechToText = FakeSTT()
    elif stt_name == "whisper":
        stt = WhisperSTT()
    elif stt_name == "google":
        stt = GoogleSTT()
    else:
        stt = GroqWhisperSTT(api_key=getattr(settings, "groq_api_key", None), fallback=GoogleSTT())

    if tr_name == "fake":
        translator: Translator = FakeTranslator()
    elif tr_name == "llm" and llm is not None:
        translator = LLMTranslator(llm)
    else:
        translator = LibTranslator()

    tts: TextToSpeech = FakeTTS() if tts_name == "fake" else GTTSProvider()
    return VoiceBundle(stt=stt, translator=translator, tts=tts)
