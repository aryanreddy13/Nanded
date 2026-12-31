"""Settings of the WhatsApp service, read from the git-ignored whatsapp_integration/.env.whatsapp."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
ENV_FILE = BASE_DIR / ".env.whatsapp"


class WhatsAppSettings(BaseSettings):
    # hide_input_in_errors: a wrong value must not end up, with a key in it, in a printed error
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)

    openwa_base_url: str = "http://127.0.0.1:2785"
    openwa_api_key: str = ""
    openwa_session_id: str = ""
    openwa_webhook_secret: str = ""

    wa_backend_url: str = "http://127.0.0.1:8000"
    wa_portal_url: str = "http://localhost:5173"
    wa_host: str = "127.0.0.1"
    wa_port: int = 8002
    wa_allowed_numbers: str = "none"  # fail-closed: nobody is answered until numbers are added

    wa_store_path: Path | None = REPO_ROOT / ".superpowers" / "wa_sessions.json"
    wa_session_ttl_s: float = 86_400.0
    wa_location_ttl_s: float = 600.0  # in memory only
    wa_max_body_bytes: int = 3_000_000  # OpenWA sends at most about 1 MB
    wa_messages_per_minute: int = 20  # of one chat
    wa_backend_timeout_s: float = 45.0


@lru_cache
def get_whatsapp_settings() -> WhatsAppSettings:
    return WhatsAppSettings()
