"""Every AI action: one AI_SYSTEM ledger entry (RULE-5) + one masked Langfuse span (RULE-6).
Summaries are short decision statements, never prompts or chain-of-thought."""
from functools import partial

from app.ledger.chain import append
from app.ledger.records import AIRecord
from app.observability.tracing import span

DETERMINISTIC = "deterministic-policy"


def log_ai(deps, *, tool: str, record_id: str, decision: str, confidence: float, summary: str,
           policy_rule: str | None, model: str = DETERMINISTIC, fcaw: dict | None = None) -> None:
    with span(tool, input={"grievance_id": record_id, "tool": tool},
              metadata={"fcaw_contributions": (fcaw or {}).get("contributions"), "fcaw_weights": (fcaw or {}).get("weights"),
                        "fcaw_dropped_signals": (fcaw or {}).get("dropped_signals"), "policy_rule": policy_rule}, trace_key=record_id) as s:
        s.update(output={"decision": decision, "confidence": round(confidence, 3), "summary": summary})
    write = getattr(deps, "record", None) or partial(append, deps.session)  # record: part of a larger transaction
    write(AIRecord(actor="AI_SYSTEM", model=model, confidence=max(0.0, min(1.0, confidence)),
                                  timestamp=deps.now(), reasoning_summary=summary[:500], tool=tool,
                                  record_id=record_id, policy_rule=policy_rule, decision=decision))
