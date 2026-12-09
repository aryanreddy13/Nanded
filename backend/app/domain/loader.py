"""Load and strictly validate a domain (district | college) from config/<name>/domain.yaml.

Fail closed: a malformed flag or a dangling reference stops the load. A sensitive flag that
cannot be read must never silently become "not sensitive" (RULE-1, RULE-2).
"""
import csv
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.domain.models import Category, Department, DomainConfig, EscalationLevel, Locality, Officer, Priority

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class DomainConfigError(Exception):
    def __init__(self, path: Path | str, row: int | None, field: str | None, message: str):
        self.path, self.row, self.field = str(path), row, field
        where = f"{Path(path).name}"
        if row is not None:
            where += f" row {row}"
        if field:
            where += f" field '{field}'"
        super().__init__(f"{where}: {message}")


def parse_bool(raw: str, *, path: Path, row: int, field: str) -> bool:
    value = (raw or "").strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    raise DomainConfigError(path, row, field, f"expected True/False, got {raw!r}")


def parse_list(raw: str) -> list[str]:
    """'All 16 sample talukas: A; B' -> ['A', 'B']; 'A; B' -> ['A', 'B']."""
    text = raw or ""
    if ":" in text:
        text = text.split(":", 1)[1]
    return [p.strip() for p in text.split(";") if p.strip()]


def read_csv(path: Path) -> list[tuple[int, dict[str, str]]]:
    """Rows with their 1-based file line number (header is line 1)."""
    if not path.exists():
        raise DomainConfigError(path, None, None, "file not found")
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [(i + 2, row) for i, row in enumerate(csv.DictReader(f))]


def _required(row: dict, field: str, path: Path, line: int) -> str:
    value = (row.get(field) or "").strip()
    if not value:
        raise DomainConfigError(path, line, field, "required value is empty")
    return value


def _int(row: dict, field: str, path: Path, line: int) -> int:
    raw = _required(row, field, path, line)
    try:
        return int(raw)
    except ValueError as e:
        raise DomainConfigError(path, line, field, f"expected integer, got {raw!r}") from e


def _load_departments(path: Path) -> dict[str, Department]:
    out: dict[str, Department] = {}
    for line, row in read_csv(path):
        dep_id = _required(row, "department_id", path, line)
        if dep_id in out:
            raise DomainConfigError(path, line, "department_id", f"duplicate {dep_id}")
        out[dep_id] = Department(
            department_id=dep_id,
            department_name=_required(row, "department_name", path, line),
            service_scope=row.get("service_scope", ""),
            jurisdiction_type=row.get("jurisdiction_type", ""),
            jurisdiction_talukas=parse_list(row.get("jurisdiction_mapping", "")),
            contact_email_demo=row.get("contact_email_demo", ""),
            contact_channel=row.get("contact_channel", ""),
            mock_webhook_id=row.get("mock_webhook_id", ""),
            is_real_contact=parse_bool(row.get("is_real_contact", ""), path=path, row=line, field="is_real_contact"),
        )
    return out


def _load_categories(path: Path, departments: dict[str, Department]) -> dict[str, Category]:
    out: dict[str, Category] = {}
    for line, row in read_csv(path):
        cat_id = _required(row, "category_id", path, line)
        if cat_id in out:
            raise DomainConfigError(path, line, "category_id", f"duplicate {cat_id}")
        dep_id = _required(row, "responsible_department_id", path, line)
        if dep_id not in departments:
            raise DomainConfigError(path, line, "responsible_department_id", f"unknown department {dep_id}")
        prio = _required(row, "default_priority", path, line).upper()
        if prio not in Priority.__members__:
            raise DomainConfigError(path, line, "default_priority", f"unknown priority {prio!r}")
        sla = _int(row, "sla_days", path, line)
        if sla < 1:
            raise DomainConfigError(path, line, "sla_days", "must be >= 1")
        flags = {
            f: parse_bool(row.get(f, ""), path=path, row=line, field=f)
            for f in ("sensitive", "identity_hiding", "auto_resolution_allowed")
        }
        out[cat_id] = Category(
            category_id=cat_id,
            category=_required(row, "category", path, line),
            subcategory=row.get("subcategory", "").strip(),
            responsible_department_id=dep_id,
            responsible_department=row.get("responsible_department", "").strip(),
            default_assignee=row.get("default_assignee", "").strip(),
            sla_days=sla,
            default_priority=Priority(prio),
            policy_note=row.get("policy_note", "").strip(),
            **flags,
        )
    return out


def _load_officers(path: Path, departments: dict[str, Department]) -> dict[str, Officer]:
    if not path.exists():
        return {}
    out: dict[str, Officer] = {}
    for line, row in read_csv(path):
        off_id = _required(row, "officer_id", path, line)
        dep_id = _required(row, "department_id", path, line)
        if dep_id not in departments:
            raise DomainConfigError(path, line, "department_id", f"unknown department {dep_id}")
        out[off_id] = Officer(
            officer_id=off_id,
            name=_required(row, "name", path, line),
            department_id=dep_id,
            jurisdiction_talukas=parse_list(row.get("jurisdiction_talukas", "")),
            qualifications=parse_list(row.get("qualifications", "")),
            max_load=_int(row, "max_load", path, line),
            level=_int(row, "level", path, line),
            supervisor_id=(row.get("supervisor_id") or "").strip() or None,
        )
    for off in out.values():
        if off.supervisor_id and off.supervisor_id not in out:
            raise DomainConfigError(path, None, "supervisor_id", f"unknown supervisor {off.supervisor_id}")
    return out


def _load_localities(path: Path) -> list[Locality]:
    if not path.exists():
        return []
    out = []
    for line, row in read_csv(path):
        try:
            out.append(
                Locality(
                    taluka=_required(row, "taluka", path, line),
                    locality=_required(row, "locality", path, line),
                    lat=float(_required(row, "lat", path, line)),
                    lon=float(_required(row, "lon", path, line)),
                    synthetic=parse_bool(row.get("synthetic", ""), path=path, row=line, field="synthetic"),
                )
            )
        except ValueError as e:
            raise DomainConfigError(path, line, "lat/lon", str(e)) from e
    return out


def load_domain(name: str, root: Path) -> DomainConfig:
    if not _NAME_RE.match(name or ""):
        raise DomainConfigError(name, None, None, "invalid domain name")
    cfg_path = root / "config" / name / "domain.yaml"
    if not cfg_path.exists():
        raise DomainConfigError(cfg_path, None, None, f"unknown domain {name!r}")
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    files = cfg.get("files") or {}
    for key in ("categories", "departments", "history"):
        if key not in files:
            raise DomainConfigError(cfg_path, None, f"files.{key}", "missing")

    departments = _load_departments(root / files["departments"])
    categories = _load_categories(root / files["categories"], departments)
    officers = _load_officers(root / files.get("roster", "__missing__"), departments)
    localities = _load_localities(root / files.get("localities", "__missing__"))
    try:
        return DomainConfig(
            name=name,
            location_levels=cfg.get("location_levels", []),
            categories=categories,
            departments=departments,
            officers=officers,
            localities=localities,
            escalation_chain=[EscalationLevel(**lvl) for lvl in cfg.get("escalation_chain", [])],
            cadence=cfg.get("cadence", {}),
            working_hours=tuple(cfg.get("working_hours", (9, 18))),
            dispute_window_hours=cfg["dispute_window_hours"],
            audit_sample_rate=cfg["audit_sample_rate"],
            require_supervisor_for_reassign=cfg["require_supervisor_for_reassign"],
            min_confidence=cfg.get("min_confidence", 0.7),
            history_path=root / files["history"],
            root=root,
        )
    except (KeyError, ValidationError, TypeError) as e:
        raise DomainConfigError(cfg_path, None, None, f"invalid domain.yaml: {e}") from e
