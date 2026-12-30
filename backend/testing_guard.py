"""For tests only: nothing leaves this PC. Real keys in `.env` once made test runs send real notices, so two things hold:
the settings do not read `.env`, and looking up any address that is not this PC is refused and remembered."""
import os
import socket

SERVICES = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "RESEND_API_KEY", "GMAIL_ADDRESS",
            "GMAIL_APP_PASSWORD", "CASE_REPORT_EMAIL", "PAGERDUTY_ROUTING_KEY", "SUPERVISOR_EMAIL", "OFFICER_EMAIL", "EMERGENCY_AMBULANCE_EMAIL",
            "EMERGENCY_POLICE_EMAIL", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID", "REDIS_URL")
HERE = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "", None}
refused: list[str] = []


def close() -> None:
    from app.config import Settings

    Settings.model_config["env_file"] = None
    os.environ.update(dict.fromkeys(SERVICES, ""))
    os.environ |= {"HMAC_SECRET": "test-secret-not-real", "DATABASE_URL": "sqlite://", "LLM_PROVIDER": "fake", "EMBEDDER": "hash", "VISION_PROVIDER": "off",
                   "VOICE_TTS": "fake", "DEMO_MODE": "false", "WATCHDOG_ENABLED": "false", "LANGFUSE_PUBLIC_TRACES": "false"}  # and never the real database
    os.environ["SARVAM_CONFIG_PATH"] = "no-such-file.json"  # never the real key: a call costs money and rings a phone
    look_up = socket.getaddrinfo

    def only_here(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        if name in HERE or name == socket.gethostname():
            return look_up(host, *args, **kwargs)
        refused.append(str(name))
        raise OSError(f"tests may not reach {name}")

    socket.getaddrinfo = only_here
