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
    twilio_account_sid: str | None = None  # citizen login: Twilio Verify texts the code and checks it
    twilio_auth_token: str | None = None
    twilio_verify_service_sid: str | None = None
    resend_api_key: str | None = None
    emergency_from: str = "Nyaya Setu <onboarding@resend.dev>"  # to reach others, use an address on a domain verified at Resend
    gmail_address: str | None = None  # mail through a Gmail account instead of Resend, with an app password
    gmail_app_password: str | None = None
    pagerduty_routing_key: str | None = None  # phones the supervisor about confidential cases
    supervisor_email: str | None = None  # told at once about confidential cases, as is the officer
    officer_email: str | None = None
    case_report_email: str | None = None  # one or more addresses, with commas; they, the supervisor and the officer get the final report of every closed case
    emergency_ambulance_email: str | None = None
    emergency_police_email: str | None = None
    embedder: str = "bm25"  # bm25 (local, default) | local (MiniLM, optional) | hash | gemini | openai  # gemini | hash | <sentence-transformers model name>
    langfuse_public_traces: bool = False  # demo only: grievance traces viewable without login (masked data)
    demo_mode: bool = False  # enables demo-only endpoints such as /api/review/{id}/ai-suggest
    watchdog_enabled: bool = False  # background SLA watchdog thread (interval from domain.yaml watchdog.interval_s)
    watchdog_interval_s: float | None = None  # override the domain interval (tests, demos)
    redis_url: str | None = None  # shared cache of policy versions; without it each process keeps its own
    processing_workers: int = 8  # threads for the checks of new complaints (app/jobs/processor.py); 0: one after the other, in the request
    policy_cache_ttl_s: int = 3600  # a fallback only: a new version clears the cache at once
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    fcaw_profile_path: str = "config/fcaw_profiles.yaml"
    repo_root: Path = REPO_ROOT
    evidence_dir: Path | None = None  # closure evidence files; default <repo>/data/evidence (git-ignored, RULE-6)
    voice_stt: str = "groq"  # groq | google | whisper | fake
    voice_translate: str = "lib"  # lib | llm | fake
    voice_tts: str = "gtts"  # gtts | fake
    sarvam_config_path: Path = Path.home() / ".nyaya-setu" / "seva-sathi.json"  # private: Sarvam's key and the outbound call settings
    callback_store_path: Path = REPO_ROOT / ".superpowers" / "callbacks.json"  # calls of the last day, numbers only as HMAC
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
