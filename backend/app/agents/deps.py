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
