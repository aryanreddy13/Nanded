"""Configuration for the dedicated voice integration service."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent


class VoiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env.voice",
        env_prefix="VOICE_",
        extra="ignore",
    )

    api_key: str = Field(default="", min_length=0)
    backend_url: str = "http://127.0.0.1:8000"
    host: str = "127.0.0.1"
    port: int = 8001
    max_body_bytes: int = 16_384
    rate_limit_requests: int = 60
    rate_limit_window_s: float = 60.0
    backend_timeout_s: float = 25.0
    backend_connect_timeout_s: float = 5.0
    # Stores ONLY session_key hash -> draft_id metadata (zero complaint text, zero PII, not a DB).
    # Located under .superpowers/ which is already git-ignored.
    binding_store_path: Path | None = REPO_ROOT / ".superpowers" / "voice_draft_bindings.json"
    # Interrupted calls (recovery.py). Empty: a call that broke off cannot be continued; everything else works.
    redis_url: str = ""
    recovery_ttl_s: int = 86_400  # after the last activity
    binding_ttl_s: float = 86_400.0  # 24 hours


@lru_cache
def get_voice_settings() -> VoiceSettings:
    return VoiceSettings()
