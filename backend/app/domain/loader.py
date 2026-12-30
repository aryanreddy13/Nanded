"""Load and strictly validate a domain (district | college) from config/<name>/domain.yaml.

Fail closed: a malformed flag or a dangling reference stops the load. A sensitive flag that
cannot be read must never silently become "not sensitive" (RULE-1, RULE-2).
"""
import csv
import logging
import re
from collections import Counter
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.domain.models import (
    AdaptivePriorityConfig, Category, ClosureConfig, Department, DomainConfig, DuplicateConfig, EscalationConfig, EscalationLevel, HotspotConfig, Locality, Officer, Place, TalukaMapConfig,
    Priority, RecurrenceConfig, TaskConfig, VerificationConfig, WatchdogConfig,
)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

CATEGORY_COLUMNS = ("category_id", "category", "responsible_department_id", "sla_days", "sensitive",
                    "identity_hiding", "default_priority", "auto_resolution_allowed")
DEPARTMENT_COLUMNS = ("department_id", "department_name", "is_real_contact")
ROSTER_COLUMNS = ("officer_id", "name", "department_id", "jurisdiction_talukas", "max_load", "level")
PLACE_COLUMNS = ("district", "district_mr", "taluka", "taluka_mr")
LOCALITY_COLUMNS = ("taluka", "locality", "lat", "lon", "synthetic")
HISTORY_COLUMNS = ("grievance_id", "complaint_text", "category_id", "department_id", "broad_location_taluka",
                   "broad_location_locality", "submission_date", "status", "priority", "sla_days", "sensitive",
                   "identity_hiding", "ai_auto_closed")


class DomainConfigError(Exception):
    def __init__(self, path: Path | str, row: int | None, field: str | None, message: str):
        self.path, self.row, self.field = str(path), row, field
        where = f"{Path(path).name}"
        if row is not None:
            where += f" row {row}"
        if field:
            where += f" column '{field}'"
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


def read_csv(path: Path, required: tuple[str, ...] = ()) -> list[tuple[int, dict[str, str]]]:
    """Rows with their 1-based file line number (header is line 1).

    Fails with file, row and column named when a required column is missing from the header, or a
    row has fewer or more cells than the header.
    """
    if not path.exists():
        raise DomainConfigError(path, None, None, "file not found")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        for col in required:
            if col not in header:
                raise DomainConfigError(path, 1, col, "column missing from header")
        rows = []
        for i, row in enumerate(reader):
            line = i + 2
            if None in row:
                raise DomainConfigError(path, line, None, "row has more cells than the header")
            for col, value in row.items():
                if value is None:
                    raise DomainConfigError(path, line, col, "row has fewer cells than the header")
            rows.append((line, {k.strip(): v for k, v in row.items()}))
        return rows


def required_cell(row: dict, field: str, path: Path, line: int) -> str:
    value = (row.get(field) or "").strip()
    if not value:
        raise DomainConfigError(path, line, field, "required value is empty")
    return value


def int_cell(row: dict, field: str, path: Path, line: int) -> int:
    raw = required_cell(row, field, path, line)
    try:
        return int(raw)
    except ValueError as e:
        raise DomainConfigError(path, line, field, f"expected integer, got {raw!r}") from e


def _load_departments(path: Path) -> dict[str, Department]:
    out: dict[str, Department] = {}
    for line, row in read_csv(path, DEPARTMENT_COLUMNS):
        dep_id = required_cell(row, "department_id", path, line)
        if dep_id in out:
            raise DomainConfigError(path, line, "department_id", f"duplicate {dep_id}")
        out[dep_id] = Department(
            department_id=dep_id,
            department_name=required_cell(row, "department_name", path, line),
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
    for line, row in read_csv(path, CATEGORY_COLUMNS):
        cat_id = required_cell(row, "category_id", path, line)
        if cat_id in out:
            raise DomainConfigError(path, line, "category_id", f"duplicate {cat_id}")
        dep_id = required_cell(row, "responsible_department_id", path, line)
        if dep_id not in departments:
            raise DomainConfigError(path, line, "responsible_department_id", f"unknown department {dep_id}")
        prio = required_cell(row, "default_priority", path, line).upper()
        if prio not in Priority.__members__:
            raise DomainConfigError(path, line, "default_priority", f"unknown priority {prio!r}")
        sla = int_cell(row, "sla_days", path, line)
        if sla < 1:
            raise DomainConfigError(path, line, "sla_days", "must be >= 1")
        again = int_cell(row, "rework_sla_days", path, line) if row.get("rework_sla_days", "").strip() else None
        if again is not None and not 1 <= again <= 365:
            raise DomainConfigError(path, line, "rework_sla_days", "must be from 1 to 365")
        flags = {
            f: parse_bool(row.get(f, ""), path=path, row=line, field=f)
            for f in ("sensitive", "identity_hiding", "auto_resolution_allowed")
        }
        out[cat_id] = Category(
            category_id=cat_id,
            category=required_cell(row, "category", path, line),
            subcategory=row.get("subcategory", "").strip(),
            responsible_department_id=dep_id,
            responsible_department=row.get("responsible_department", "").strip(),
            default_assignee=row.get("default_assignee", "").strip(),
            sla_days=sla,
            default_priority=Priority(prio),
            policy_note=row.get("policy_note", "").strip(),
            rework_sla_days=again,
            **flags,
        )
    return out


def protect(categories: dict[str, Category], always: tuple[str, ...]) -> dict[str, Category]:
    """The categories with those named in `always_sensitive` marked as sensitive. It only ever adds protection: what the
    list itself marks stays marked. The citizen of such a case is hidden only where the list says so."""
    if unknown := set(always) - {c.category for c in categories.values()}:
        logging.getLogger("nyaya.domain").warning("always_sensitive names categories that are not in the list: %s", sorted(unknown))
    return {k: c.model_copy(update={"sensitive": True, "auto_resolution_allowed": False}) if c.category in always else c for k, c in categories.items()}


def _load_officers(path: Path, departments: dict[str, Department]) -> dict[str, Officer]:
    if not path.exists():
        return {}
    out: dict[str, Officer] = {}
    for line, row in read_csv(path, ROSTER_COLUMNS):
        off_id = required_cell(row, "officer_id", path, line)
        dep_id = required_cell(row, "department_id", path, line)
        if dep_id not in departments:
            raise DomainConfigError(path, line, "department_id", f"unknown department {dep_id}")
        out[off_id] = Officer(
            officer_id=off_id,
            name=required_cell(row, "name", path, line),
            department_id=dep_id,
            jurisdiction_talukas=parse_list(row.get("jurisdiction_talukas", "")),
            qualifications=parse_list(row.get("qualifications", "")),
            max_load=int_cell(row, "max_load", path, line),
            level=int_cell(row, "level", path, line),
            supervisor_id=(row.get("supervisor_id") or "").strip() or None,
        )
    for off in out.values():
        if off.supervisor_id and off.supervisor_id not in out:
            raise DomainConfigError(path, None, "supervisor_id", f"unknown supervisor {off.supervisor_id}")
    return out


def _load_reserve(path: Path) -> dict[str, Officer]:
    """Officers whose departments the shipped directory does not have yet (a later policy adds them)."""
    if not path.exists():
        return {}
    names = {row["department_id"].strip() for _, row in read_csv(path, ROSTER_COLUMNS)}
    return _load_officers(path, dict.fromkeys(names))


def _with_seniors(path: Path, departments: dict[str, Department], officers: dict[str, Officer], reserve: dict[str, Officer]) -> tuple[dict, dict]:
    """The senior officers, one level above the supervisors, kept in a file of their own. Those of a department that only
    a later policy has go to the reserve, like the rest of its staff."""
    seniors = _load_reserve(path)
    if both := set(seniors) & (set(officers) | set(reserve)):
        raise DomainConfigError(path, None, "officer_id", f"already in the roster: {sorted(both)}")
    return ({**officers, **{k: o for k, o in seniors.items() if o.department_id in departments}},
            {**reserve, **{k: o for k, o in seniors.items() if o.department_id not in departments}})


def _with_heads(path: Path, heads: dict, officers: dict[str, Officer]) -> dict[str, Officer]:
    """`taluka_heads`: officer -> talukas, or "all" for the whole jurisdiction. Nobody becomes one by level."""
    out = dict(officers)
    for who, where in (heads or {}).items():
        if who not in out:
            raise DomainConfigError(path, None, "taluka_heads", f"unknown officer {who}")
        own = out[who].jurisdiction_talukas
        talukas = own if where == "all" else [str(t) for t in where]
        if outside := set(talukas) - set(own):
            raise DomainConfigError(path, None, "taluka_heads", f"{who} does not cover {sorted(outside)}")
        out[who] = out[who].model_copy(update={"head_of_talukas": tuple(talukas)})
    return out


def _load_localities(path: Path) -> list[Locality]:
    if not path.exists():
        return []
    out = []
    for line, row in read_csv(path, LOCALITY_COLUMNS):
        try:
            out.append(
                Locality(
                    taluka=required_cell(row, "taluka", path, line),
                    locality=required_cell(row, "locality", path, line),
                    lat=float(required_cell(row, "lat", path, line)),
                    lon=float(required_cell(row, "lon", path, line)),
                    synthetic=parse_bool(row.get("synthetic", ""), path=path, row=line, field="synthetic"),
                )
            )
        except ValueError as e:
            raise DomainConfigError(path, line, "lat/lon", str(e)) from e
    return out


def _degrees(row: dict, column: str, path: Path, line: int) -> float | None:
    raw = (row.get(column) or "").strip()
    try:
        return float(raw) if raw else None
    except ValueError as e:
        raise DomainConfigError(path, line, column, f"not a number: {raw!r}") from e


def _load_places(path: Path) -> list[Place]:
    if not path.exists():
        return []
    rows = read_csv(path, PLACE_COLUMNS)
    names = Counter(row["taluka"].strip() for _, row in rows)
    out, seen = [], set()
    for line, row in rows:
        name, district = required_cell(row, "taluka", path, line), required_cell(row, "district", path, line)
        pid = name if names[name] == 1 else f"{name} ({district})"
        if pid in seen:
            raise DomainConfigError(path, line, "taluka", f"duplicate {pid}")
        seen.add(pid)
        out.append(Place(id=pid, name=name, name_mr=required_cell(row, "taluka_mr", path, line), district=district,
                         district_mr=required_cell(row, "district_mr", path, line),
                         aliases=parse_list(row.get("aliases", "")), needs_cue=parse_list(row.get("needs_cue", "")),
                         lat=_degrees(row, "lat", path, line), lon=_degrees(row, "lon", path, line)))
    return out


def _load_tasks(path: Path, categories: dict[str, Category], officers: dict[str, Officer]) -> TaskConfig:
    if not path.exists():
        return TaskConfig()
    try:
        tasks = TaskConfig(**(yaml.safe_load(path.read_text(encoding="utf-8")) or {}))
    except (ValidationError, TypeError) as e:
        raise DomainConfigError(path, None, None, f"invalid: {e}") from e
    if unknown := set(tasks.work) - set(categories):
        raise DomainConfigError(path, None, "work", f"unknown category {sorted(unknown)}")
    if tasks.senior_officer_id and tasks.senior_officer_id not in officers:
        raise DomainConfigError(path, None, "senior_officer_id", f"unknown officer {tasks.senior_officer_id}")
    return tasks


def _load_verification(cfg: dict) -> VerificationConfig:
    from app.evidence.checks import RESULTS

    v = VerificationConfig(**(cfg.get("verification") or {}))
    if v.reminder_hours and v.reminder_hours[-1] >= cfg["dispute_window_hours"]:
        raise TypeError("verification.reminder_hours must lie within dispute_window_hours")
    if unknown := set(v.findings) - set(RESULTS):
        raise TypeError(f"verification.findings names unknown findings {sorted(unknown)}")
    return v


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
    always = tuple(cfg.get("always_sensitive") or ())
    categories = protect(_load_categories(root / files["categories"], departments), always)
    officers = _load_officers(root / files.get("roster", "__missing__"), departments)
    officers, reserve = _with_seniors(root / files.get("senior_roster", "__missing__"), departments, officers,
                                      _load_reserve(root / files.get("reserve_roster", "__missing__")))
    officers = _with_heads(cfg_path, cfg.get("taluka_heads"), officers)
    localities = _load_localities(root / files.get("localities", "__missing__"))
    places = _load_places(root / files.get("places", "__missing__"))
    tasks = _load_tasks(root / files.get("department_tasks", "__missing__"), categories, officers)
    try:
        return DomainConfig(
            name=name,
            location_levels=cfg.get("location_levels", []),
            categories=categories,
            always_sensitive=always,
            departments=departments,
            officers=officers,
            localities=localities,
            escalation_chain=[EscalationLevel(**lvl) for lvl in cfg.get("escalation_chain", [])],
            cadence=cfg.get("cadence", {}),
            working_hours=tuple(cfg.get("working_hours", (9, 18))),
            utc_offset_minutes=int(cfg.get("utc_offset_minutes", 330)),
            dispute_window_hours=cfg["dispute_window_hours"],
            rework_sla_days=cfg.get("rework_sla_days", 3),
            audit_sample_rate=cfg["audit_sample_rate"],
            require_supervisor_for_reassign=cfg["require_supervisor_for_reassign"],
            min_confidence=cfg.get("min_confidence", 0.7),
            vulnerable_site_keywords=cfg.get("vulnerable_site_keywords", []),
            coordination_department_id=cfg.get("coordination_department_id"),
            precedent_similarity_floor=float(cfg.get("precedent_similarity_floor", 0.35)),
            precedent_similarity_floor_by_embedder={k: float(v) for k, v in (cfg.get("precedent_similarity_floor_by_embedder") or {}).items()},
            place_aliases={str(k): [str(a) for a in v] for k, v in (cfg.get("place_aliases") or {}).items()},
            places=places,
            recurrence=RecurrenceConfig(**(cfg.get("recurrence") or {})),
            tasks=tasks,
            area_name=cfg.get("area_name") or {},
            duplicates=DuplicateConfig(**(cfg.get("duplicates") or {})),
            watchdog=WatchdogConfig(**(cfg.get("watchdog") or {})),
            closure=ClosureConfig(**(cfg.get("closure") or {})),
            verification=_load_verification(cfg),
            history_path=root / files["history"],
            reserve_officers=reserve,
            hotspots=HotspotConfig(**(cfg.get("hotspots") or {})),
            taluka_map=TalukaMapConfig(**(cfg.get("taluka_map") or {})),
            adaptive_priority=AdaptivePriorityConfig(**(cfg.get("adaptive_priority") or {})),
            escalation=EscalationConfig(**(cfg.get("escalation") or {})),
            policy_updates=root / files["policy_updates"] if files.get("policy_updates") else None,
            root=root,
        )
    except (KeyError, ValidationError, TypeError) as e:
        raise DomainConfigError(cfg_path, None, None, f"invalid domain.yaml: {e}") from e
