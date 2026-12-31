from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlmodel import Session

from app.core.auditor import ConformalCalibrator
from app.core.fcaw.profiles import Profile, Tiers
from app.core.models.case_memory import CaseMemory
from app.domain.models import DomainConfig


@dataclass
class Deps:
    session: Session
    domain: DomainConfig
    llm: Any
    case_memory: CaseMemory
    calibrator: ConformalCalibrator
    profiles: dict[str, Profile]
    tiers: Tiers
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    notifier: Any = None
    notify_dispatcher: Any = None
    embedder: Any = None  # duplicate scoring; defaults to the case-memory embedder
    record: Any = None  # adds audit entries to a larger transaction (chain.in_one) instead of committing each
    delay_model: Any = None  # KM delay model; None skips ETA / breach estimates

    def dup_embedder(self):
        """Same embedder as case memory (BM25 fitted on history by default); hash bag when none is available."""
        if self.embedder is None:
            self.embedder = getattr(self.case_memory, "embedder", None)
            if self.embedder is None:
                from app.core.models.embeddings import HashEmbedder

                self.embedder = HashEmbedder()
        return self.embedder
