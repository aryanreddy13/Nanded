"""S_f = sum_i w_f,i * x_i. Scores are recommendations (RULE-7); policy overrides sit above them."""
from pydantic import BaseModel

from app.core.fcaw.profiles import Profile, TierName, Tiers


class FCAWResult(BaseModel):
    function: str
    signals: dict[str, float]
    weights: dict[str, float]
    contributions: dict[str, float]
    score: float
    tier: TierName
    policy_overrides: list[str]
    dropped_signals: list[str] = []
    explanation: str
    label: str = "recommendation"


def score(function: str, signals: dict[str, float], profiles: dict[str, Profile], tiers: Tiers,
          overrides: list[str] | None = None, missing: list[str] | tuple[str, ...] = ()) -> FCAWResult:
    """missing: signals with no evidence at all. They are dropped and the remaining weights renormalised,
    so absent evidence neither helps nor hurts (unlike evidence that disagrees, which scores 0)."""
    profile = profiles[function]
    dropped = [n for n in profile.weights if n in set(missing)]
    present = {n: w for n, w in profile.weights.items() if n not in dropped}
    if not present or sum(present.values()) <= 0:
        raise ValueError(f"{function}: every signal is missing")
    absent = [name for name in present if name not in signals]
    if absent:
        raise ValueError(f"{function}: missing signal(s) {', '.join(absent)}")
    norm = sum(present.values())
    weights = {n: w / norm for n, w in present.items()}
    clipped = {name: min(1.0, max(0.0, float(signals[name]))) for name in weights}
    contributions = {name: weights[name] * clipped[name] for name in weights}
    total = sum(contributions.values())
    top = sorted(contributions.items(), key=lambda kv: -kv[1])[:2]
    explanation = f"{function} {total:.2f}: mostly " + " and ".join(f"{n} ({v:.2f})" for n, v in top)
    if dropped:
        explanation += f"; dropped {', '.join(dropped)} (no evidence), weights renormalised"
    return FCAWResult(function=function, signals=clipped, weights=weights, contributions=contributions,
                      score=total, tier=tiers.tier(total), policy_overrides=list(overrides or []), explanation=explanation,
                      dropped_signals=dropped)
