"""Send one span carrying fake PII through the masked tracer. Open the trace in Langfuse and
check that only placeholders appear. Needs LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY in .env."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.observability.tracing import dropped_count, get_langfuse, span  # noqa: E402

client = get_langfuse()
if client is None:
    sys.exit("No Langfuse keys configured; masking is covered by tests/privacy/test_mask.py")
with span("trace_smoke", input={"text": "My name is Ravi Patil, call 9876543210", "lat": 19.15, "lon": 77.31,
                                "taluka": "Nanded"}) as s:
    s.update(output={"decision": "ROUTE", "note": "email ravi@example.com"})
client.flush()
print(f"sent; dropped payloads so far: {dropped_count()}. Check the 'trace_smoke' trace in Langfuse.")
