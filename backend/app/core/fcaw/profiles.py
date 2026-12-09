"""FCAW profiles: per-function signal weights (sum to 1) and tier thresholds, from YAML."""
import math
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

TierName = Literal["Low", "Medium", "High", "Critical"]


class Profile(BaseModel):
    function: str
    weights: dict[str, float]

    @model_validator(mode="after")
    def _check(self):
        if any(w < 0 for w in self.weights.values()):
            raise ValueError("weights must be >= 0")
        if not math.isclose(sum(self.weights.values()), 1.0, abs_tol=1e-6):
            raise ValueError(f"weights for {self.function} must sum to 1, got {sum(self.weights.values())}")
        return self


class Tiers(BaseModel):
    medium: float = 0.35
    high: float = 0.6
    critical: float = 0.8

    def tier(self, score: float) -> TierName:
        if score >= self.critical:
            return "Critical"
        if score >= self.high:
            return "High"
        if score >= self.medium:
            return "Medium"
        return "Low"


def load_profiles(path: Path) -> tuple[dict[str, Profile], Tiers]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    profiles = {name: Profile(function=name, weights=w) for name, w in raw["functions"].items()}
    return profiles, Tiers(**raw.get("tiers", {}))
