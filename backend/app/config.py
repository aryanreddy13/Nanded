"""Settings and domain selection. The project name lives only in `Settings.app_name`."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_name: str = "Nyaya Setu"
    domain: str = "district"
    database_url: str = "sqlite:///./nyaya.db"
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    hmac_secret: str = "change-me"
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    n8n_webhook_base: str = "http://localhost:5678/webhook-test"
    repo_root: Path = REPO_ROOT


@lru_cache
def get_settings() -> Settings:
    return Settings()
