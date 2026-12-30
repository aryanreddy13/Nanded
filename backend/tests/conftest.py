import pytest
import os

# Tests never touch real services: override anything .env might provide.
os.environ["HMAC_SECRET"] = "test-secret-not-real"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["LLM_PROVIDER"] = "fake"
for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
            "RESEND_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "CASE_REPORT_EMAIL", "PAGERDUTY_ROUTING_KEY", "SUPERVISOR_EMAIL", "OFFICER_EMAIL", "EMERGENCY_AMBULANCE_EMAIL", "EMERGENCY_POLICE_EMAIL",
            "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID", "REDIS_URL"):
    os.environ[key] = ""
os.environ["SARVAM_CONFIG_PATH"] = "no-such-file.json"  # never the real key: a call costs money and rings a phone
os.environ["EMBEDDER"] = "hash"
os.environ["VISION_PROVIDER"] = "off"  # tests inject a fake reader; the real model is never loaded
os.environ["DEMO_MODE"] = "false"  # .env may enable it for live demos; tests opt in explicitly
os.environ["WATCHDOG_ENABLED"] = "false"  # likewise: a background tick would add alerts in the middle of a test
os.environ["LANGFUSE_PUBLIC_TRACES"] = "false"


@pytest.fixture(autouse=True)
def checks_finish_first(request, monkeypatch):
    """The checks after a submission run side by side as on a real server, but the request waits for them, so that a test
    can look at the result. Tests marked `background` see it as a citizen does."""
    from app.jobs.processor import Processor

    monkeypatch.setattr(Processor, "RETRY_S", (0, 0))
    if request.node.get_closest_marker("background"):
        return
    start = Processor.start

    def start_and_wait(self, gid):
        start(self, gid)
        self.wait(gid)

    monkeypatch.setattr(Processor, "start", start_and_wait)


@pytest.fixture
def supervisor_first(monkeypatch):
    """The other setting of `closure.approval`: a senior officer sees what the checks do not pass before the citizen is asked."""
    monkeypatch.setattr("app.core.closure_flow.citizen_first", lambda domain: False)
