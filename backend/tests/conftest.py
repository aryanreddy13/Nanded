import os

# Tests never touch real services: override anything .env might provide.
os.environ["HMAC_SECRET"] = "test-secret-not-real"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["LLM_PROVIDER"] = "fake"
for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
            "RESEND_API_KEY", "CASE_REPORT_EMAIL", "PAGERDUTY_ROUTING_KEY", "SUPERVISOR_EMAIL", "OFFICER_EMAIL", "EMERGENCY_AMBULANCE_EMAIL", "EMERGENCY_POLICE_EMAIL",
            "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID", "REDIS_URL"):
    os.environ[key] = ""
os.environ["EMBEDDER"] = "hash"
os.environ["VISION_PROVIDER"] = "off"  # tests inject a fake reader; the real model is never loaded
os.environ["DEMO_MODE"] = "false"  # .env may enable it for live demos; tests opt in explicitly
os.environ["WATCHDOG_ENABLED"] = "false"  # likewise: a background tick would add alerts in the middle of a test
os.environ["LANGFUSE_PUBLIC_TRACES"] = "false"
