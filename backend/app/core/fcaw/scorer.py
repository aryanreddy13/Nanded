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
    explanation: str
    label: str = "recommendation"


def score(function: str, signals: dict[str, float], profiles: dict[str, Profile], tiers: Tiers,
          overrides: list[str] | None = None) -> FCAWResult:
    profile = profiles[function]
    missing = [name for name in profile.weights if name not in signals]
    if missing:
        raise ValueError(f"{function}: missing signal(s) {', '.join(missing)}")
    clipped = {name: min(1.0, max(0.0, float(signals[name]))) for name in profile.weights}
    contributions = {name: profile.weights[name] * clipped[name] for name in profile.weights}
    total = sum(contributions.values())
    top = sorted(contributions.items(), key=lambda kv: -kv[1])[:2]
    explanation = f"{function} {total:.2f}: mostly " + " and ".join(f"{n} ({v:.2f})" for n, v in top)
    return FCAWResult(function=function, signals=clipped, weights=dict(profile.weights), contributions=contributions,
                      score=total, tier=tiers.tier(total), policy_overrides=list(overrides or []), explanation=explanation)
