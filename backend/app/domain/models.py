"""Typed domain configuration. Every value here is read from config/ or data/, never hard-coded."""
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Category(_Frozen):
    category_id: str
    category: str
    subcategory: str
    responsible_department_id: str
    responsible_department: str
    default_assignee: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: Priority
    auto_resolution_allowed: bool
    policy_note: str = ""


class Department(_Frozen):
    department_id: str
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_talukas: list[str]
    contact_email_demo: str
    contact_channel: str
    mock_webhook_id: str
    is_real_contact: bool


class Officer(_Frozen):
    officer_id: str
    name: str
    department_id: str
    jurisdiction_talukas: list[str]
    qualifications: list[str]
    max_load: int
    level: int
    supervisor_id: str | None = None


class Locality(_Frozen):
    taluka: str
    locality: str
    lat: float
    lon: float
    synthetic: bool


class EscalationLevel(_Frozen):
    level: int
    role: str


class DomainConfig(_Frozen):
    name: str
    location_levels: list[str]
    categories: dict[str, Category]
    departments: dict[str, Department]
    officers: dict[str, Officer]
    localities: list[Locality]
    escalation_chain: list[EscalationLevel]
    cadence: dict
    working_hours: tuple[int, int] = (9, 18)
    dispute_window_hours: int
    audit_sample_rate: float
    require_supervisor_for_reassign: bool
    min_confidence: float = 0.7
    vulnerable_site_keywords: list[str] = []
    place_aliases: dict[str, list[str]] = {}
    precedent_similarity_floor: float = 0.35
    precedent_similarity_floor_by_embedder: dict[str, float] = {}

    def similarity_floor(self, embedder: str | None) -> float:
        return float(self.precedent_similarity_floor_by_embedder.get(embedder or "", self.precedent_similarity_floor))
    history_path: Path
    root: Path
