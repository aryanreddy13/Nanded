"""The demo scripts start a server of their own. It must never see the real keys of `.env`: on Windows an empty variable is
removed when it is only inherited, and the server would then read the real one from the file."""
import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
STARTING = [p for p in SCRIPTS.glob("demo*.py") if "subprocess.Popen(" in p.read_text(encoding="utf-8")]


@pytest.mark.parametrize("script", STARTING, ids=lambda p: p.name)
def test_a_demo_server_gets_its_quiet_settings_passed(script):
    text = script.read_text(encoding="utf-8")
    for call in re.findall(r"subprocess\.Popen\((.*?)\)\n", text, re.S):
        assert "env=dict(os.environ)" in call


def test_every_outside_service_is_switched_off():
    text = (SCRIPTS / "demo_policy.py").read_text(encoding="utf-8")
    quiet = re.search(r"QUIET = \((.*?)\)", text, re.S).group(1)
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "LANGFUSE_SECRET_KEY", "RESEND_API_KEY", "GMAIL_APP_PASSWORD", "PAGERDUTY_ROUTING_KEY", "TWILIO_AUTH_TOKEN"):
        assert key in quiet
