"""Settings and domain selection. The project name lives only in `Settings.app_name`."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore", validate_default=True)

    app_name: str = "Nyaya Setu"
    domain: str = "district"
    database_url: str = "sqlite:///./nyaya.db"
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    hmac_secret: str = "change-me"
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    # Emergency alerts by email (Resend). Off until the key and an address are set.
    resend_api_key: str | None = None
    emergency_from: str = "Nyaya Setu <onboarding@resend.dev>"  # to reach others, use an address on a domain verified at Resend
    emergency_ambulance_email: str | None = None
    emergency_police_email: str | None = None
    n8n_enabled: bool = False  # forward notifications to local n8n test webhooks (RULE-9)
    n8n_webhook_base: str = "http://localhost:5678/webhook-test"
    embedder: str = "bm25"  # bm25 (local, default) | local (MiniLM, optional) | hash | gemini | openai  # gemini | hash | <sentence-transformers model name>
    langfuse_public_traces: bool = False  # demo only: grievance traces viewable without login (masked data)
    demo_mode: bool = False  # enables demo-only endpoints such as /api/review/{id}/ai-suggest
    watchdog_enabled: bool = False  # background SLA watchdog thread (interval from domain.yaml watchdog.interval_s)
    watchdog_interval_s: float | None = None  # override the domain interval (tests, demos)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    fcaw_profile_path: str = "config/fcaw_profiles.yaml"
    repo_root: Path = REPO_ROOT
    evidence_dir: Path | None = None  # closure evidence files; default <repo>/data/evidence (git-ignored, RULE-6)
    voice_stt: str = "groq"  # groq | google | whisper | fake
    voice_translate: str = "lib"  # lib | llm | fake
    voice_tts: str = "gtts"  # gtts | fake
    vision_provider: str = "off"  # off | siglip (photo checks on this machine; needs requirements-vision.txt)

    @field_validator("database_url")
    @classmethod
    def _anchor_sqlite(cls, url: str) -> str:
        """One DB file for every entry point: relative SQLite paths resolve against the repo root."""
        prefix = "sqlite:///"
        if not url.startswith(prefix):
            return url
        path = url[len(prefix):]
        if path in ("", ":memory:") or path.startswith("/") or Path(path).is_absolute():
            return url
        return prefix + (REPO_ROOT / path).resolve().as_posix()


@lru_cache
def get_settings() -> Settings:
    return Settings()
