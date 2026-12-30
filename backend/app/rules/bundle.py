"""One policy update: four CSV files that replace the category master, the department directory, the local rules and
the intake questions together. Everything is checked before anything is used, and every problem is reported with its
file, row and column. Values from the files are quoted; citizens' data never is, because none is in them."""
import csv
import hashlib
import io
import re
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.domain.loader import parse_list, protect
from app.domain.models import Category, Department, DomainConfig, FieldDef, LocalRule, Priority

MASTER, DEPARTMENTS, RULES, FIELDS = "grievance_category_master.csv", "department_directory.csv", "local_rules.csv", "fields.csv"
FILES = (MASTER, DEPARTMENTS, RULES, FIELDS)
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ISSUES = 50

_NEEDED = {
    MASTER: ("category_id", "category", "subcategory", "responsible_department_id", "responsible_department", "sla_days",
             "sensitive", "identity_hiding", "default_priority", "auto_resolution_allowed", "required_fields"),
    DEPARTMENTS: ("department_id", "department_name", "jurisdiction_mapping", "mock_webhook_id", "is_real_contact"),
    RULES: ("category_id", "taluka", "department_id", "sla_days", "require_review"),
    FIELDS: ("field_id", "prompt", "type", "constraint"),
}
_OPTIONAL = {MASTER: {"default_assignee", "policy_note", "evidence_mode", "escalation_hours", "rework_sla_days"},
             DEPARTMENTS: {"service_scope", "jurisdiction_type", "contact_email_demo", "contact_channel", "notes"}}
EVIDENCE_MODES = ("before_after", "officer_note")
MAX_SLA_DAYS = 365


class Issue(BaseModel):
    file: str
    row: int | None = None  # as a spreadsheet shows it: the header is row 1
    column: str | None = None
    message: str


class BadUpdate(Exception):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(i.message for i in issues[:3]))


@dataclass
class Bundle:
    files: dict[str, str]
    digest: str
    categories: dict[str, Category]
    departments: dict[str, Department]
    local_rules: dict[tuple[str, str], LocalRule]
    fields: dict[str, FieldDef]


@dataclass
class _Check:
    issues: list[Issue] = field(default_factory=list)

    def bad(self, file: str, row: int | None, column: str | None, message: str) -> None:
        self.issues.append(Issue(file=file, row=row, column=column, message=message))


def _q(value: str) -> str:
    return repr(value if len(value) <= 60 else value[:57] + "...")


def clean(files: dict[str, bytes | str]) -> dict[str, str]:
    """The files as text, whatever their line ends and byte order mark."""
    out, check = {}, _Check()
    for name in FILES:
        raw = files.get(name)
        if raw is None:
            check.bad(name, None, None, "this file is missing; an update needs all four files")
            continue
        if len(raw) > MAX_FILE_BYTES:
            check.bad(name, None, None, "the file is larger than 2 MB")
            continue
        try:
            text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw.lstrip("\ufeff")
        except UnicodeDecodeError:
            check.bad(name, None, None, "the file is not UTF-8 text")
            continue
        out[name] = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n") + "\n"
    if check.issues:
        raise BadUpdate(check.issues)
    return out


def digest(files: dict[str, str]) -> str:
    return hashlib.sha256("\0".join(f"{n}\0{files[n]}" for n in FILES).encode()).hexdigest()


def _table(name: str, text: str, check: _Check) -> list[tuple[int, dict[str, str]]]:
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader, [])]
    known = set(_NEEDED[name]) | _OPTIONAL.get(name, set())
    for col in _NEEDED[name]:
        if col not in header:
            check.bad(name, 1, col, f"column {col} is missing")
    for col in header:
        if header.count(col) > 1:
            check.bad(name, 1, col, f"column {col} appears twice")
        elif col not in known:
            check.bad(name, 1, col or None, f"column {_q(col)} is not one this system understands")
    rows = []
    if check.issues and any(i.file == name for i in check.issues):
        return rows
    for cells in reader:
        if not cells:
            continue
        if len(cells) != len(header):
            check.bad(name, reader.line_num, None, f"the row has {len(cells)} cells and the header has {len(header)}")
            continue
        rows.append((reader.line_num, {h: c.strip() for h, c in zip(header, cells)}))
    if not rows and not any(i.file == name for i in check.issues) and name != RULES:
        check.bad(name, None, None, "the file has no rows")
    return rows


def _bool(row: dict, col: str, name: str, line: int, check: _Check) -> bool:
    v = row[col]
    if v not in ("True", "False"):
        check.bad(name, line, col, f"{_q(v)} is not True or False")
    return v == "True"


def _days(row: dict, name: str, line: int, check: _Check, col: str = "sla_days") -> int:
    v = row[col]
    if not re.fullmatch(r"-?\d+", v):
        check.bad(name, line, col, f"{_q(v)} is not a whole number of days")
        return 1
    if not 1 <= int(v) <= MAX_SLA_DAYS:
        check.bad(name, line, col, f"a deadline of {int(v)} days is not possible; it must be from 1 to {MAX_SLA_DAYS}")
        return 1
    return int(v)


def _filled(row: dict, cols: tuple[str, ...], name: str, line: int, check: _Check) -> bool:
    empty = [c for c in cols if not row[c]]
    for c in empty:
        check.bad(name, line, c, f"{c} is empty")
    return not empty


def _departments(rows, check: _Check) -> dict[str, Department]:
    out: dict[str, Department] = {}
    for line, r in rows:
        if not _filled(r, ("department_id", "department_name", "mock_webhook_id"), DEPARTMENTS, line, check):
            continue
        did = r["department_id"]
        if did in out:
            check.bad(DEPARTMENTS, line, "department_id", f"department {did} is listed twice")
        if _bool(r, "is_real_contact", DEPARTMENTS, line, check) or not r["mock_webhook_id"].upper().startswith("MOCK-WEBHOOK-"):
            check.bad(DEPARTMENTS, line, "mock_webhook_id", f"department {did} must use a mock contact; real ones are never called")
        out[did] = Department(
            department_id=did, department_name=r["department_name"], service_scope=r.get("service_scope", ""),
            jurisdiction_type=r.get("jurisdiction_type", ""), jurisdiction_talukas=parse_list(r["jurisdiction_mapping"]),
            contact_email_demo=r.get("contact_email_demo", ""), contact_channel=r.get("contact_channel", ""),
            mock_webhook_id=r["mock_webhook_id"], is_real_contact=False)
    return out


def _fields(rows, check: _Check) -> dict[str, FieldDef]:
    out: dict[str, FieldDef] = {}
    for line, r in rows:
        if not _filled(r, ("field_id", "prompt", "type"), FIELDS, line, check):
            continue
        fid, kind, rule = r["field_id"], r["type"], r["constraint"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", fid) or fid in ("category", "taluka", "description"):
            check.bad(FIELDS, line, "field_id", f"{_q(fid)} cannot be used as a field name")
        if fid in out:
            check.bad(FIELDS, line, "field_id", f"field {fid} is defined twice")
        low = high = None
        options: tuple[str, ...] = ()
        if kind == "integer":
            m = re.fullmatch(r"(-?\d+)\.\.(-?\d+)", rule)
            if not m or int(m[1]) > int(m[2]):
                check.bad(FIELDS, line, "constraint", f"{_q(rule)} is not a range such as 1..500")
            else:
                low, high = int(m[1]), int(m[2])
        elif kind == "enum":
            options = tuple(o.strip() for o in rule.split("|"))
            if len(options) < 2 or "" in options or len(set(options)) != len(options):
                check.bad(FIELDS, line, "constraint", f"{_q(rule)} is not a list of different choices such as a|b")
        elif kind not in ("text", "boolean"):
            check.bad(FIELDS, line, "type", f"{_q(kind)} is not text, integer, boolean or enum")
        elif rule:
            check.bad(FIELDS, line, "constraint", f"a {kind} question takes no constraint, but has {_q(rule)}")
        if kind in ("text", "integer", "boolean", "enum"):
            out[fid] = FieldDef(field_id=fid, prompt=r["prompt"], type=kind, low=low, high=high, options=options)
    return out


def _categories(rows, departments, fields, check: _Check) -> dict[str, Category]:
    out: dict[str, Category] = {}
    seen: dict[str, int] = {}
    for line, r in rows:
        if not _filled(r, ("category_id", "category", "subcategory", "responsible_department_id"), MASTER, line, check):
            continue
        cid, did = r["category_id"], r["responsible_department_id"]
        if cid in seen:
            check.bad(MASTER, line, "category_id", f"category {cid} is listed twice; it is already in row {seen[cid]}")
        seen.setdefault(cid, line)
        if did not in departments:
            check.bad(MASTER, line, "responsible_department_id", f"category {cid} goes to department {did}, which is not in {DEPARTMENTS}")
        elif r["responsible_department"] != departments[did].department_name:
            check.bad(MASTER, line, "responsible_department",
                      f"category {cid} names {_q(r['responsible_department'])}, but {did} is {_q(departments[did].department_name)}")
        flags = {c: _bool(r, c, MASTER, line, check) for c in ("sensitive", "identity_hiding", "auto_resolution_allowed")}
        if flags["auto_resolution_allowed"] and (flags["sensitive"] or flags["identity_hiding"]):
            check.bad(MASTER, line, "auto_resolution_allowed", f"category {cid} is protected, so it may never be closed automatically")
        prio = r["default_priority"]
        if prio not in Priority.__members__:
            check.bad(MASTER, line, "default_priority", f"{_q(prio)} is not LOW, MEDIUM, HIGH or CRITICAL")
            prio = "MEDIUM"
        asked = [f.strip() for f in r["required_fields"].split("|")] if r["required_fields"] else []
        for f in dict.fromkeys(asked):
            if f not in fields:
                check.bad(MASTER, line, "required_fields", f"category {cid} asks for {_q(f)}, which is not defined in {FIELDS}")
            elif asked.count(f) > 1:
                check.bad(MASTER, line, "required_fields", f"category {cid} asks for {f} twice")
        mode = r.get("evidence_mode") or None
        if mode and mode not in EVIDENCE_MODES:
            check.bad(MASTER, line, "evidence_mode", f"{_q(mode)} is not {' or '.join(EVIDENCE_MODES)}")
        hours, raw = None, r.get("escalation_hours") or ""
        if raw:
            m = re.fullmatch(r"(\d+)\|(\d+)", raw)
            if not m or not int(m[1]) or not int(m[2]):
                check.bad(MASTER, line, "escalation_hours", f"{_q(raw)} is not two positive numbers of hours such as 24|12")
            else:
                hours = (int(m[1]), int(m[2]))
        out.setdefault(cid, Category(
            category_id=cid, category=r["category"], subcategory=r["subcategory"], responsible_department_id=did,
            responsible_department=r["responsible_department"], default_assignee=r.get("default_assignee", ""),
            sla_days=_days(r, MASTER, line, check), default_priority=Priority(prio), policy_note=r.get("policy_note", ""),
            required_fields=tuple(asked), evidence_mode=mode, escalation_hours=hours,
            rework_sla_days=_days(r, MASTER, line, check, "rework_sla_days") if r.get("rework_sla_days") else None, **flags))
    return out


def _local_rules(rows, categories, departments, check: _Check) -> dict[tuple[str, str], LocalRule]:
    out: dict[tuple[str, str], LocalRule] = {}
    talukas = {t for d in departments.values() for t in d.jurisdiction_talukas}
    for line, r in rows:
        if not _filled(r, ("category_id", "taluka", "department_id"), RULES, line, check):
            continue
        cid, tal, did = r["category_id"], r["taluka"], r["department_id"]
        if cid not in categories:
            check.bad(RULES, line, "category_id", f"category {cid} is not in {MASTER}")
        if tal not in talukas:
            check.bad(RULES, line, "taluka", f"no department works in {_q(tal)}")
        if did not in departments:
            check.bad(RULES, line, "department_id", f"department {did} is not in {DEPARTMENTS}")
        elif tal in talukas and tal not in departments[did].jurisdiction_talukas:
            check.bad(RULES, line, "department_id", f"department {did} does not work in {tal}")
        if (cid, tal) in out:
            check.bad(RULES, line, "taluka", f"there are two rules for {cid} in {tal}")
        out[cid, tal] = LocalRule(department_id=did, sla_days=_days(r, RULES, line, check),
                                  require_review=_bool(r, "require_review", RULES, line, check))
    return out


def read(files: dict[str, bytes | str]) -> Bundle:
    """Check and parse an update, or raise BadUpdate with everything that is wrong with it."""
    text, check = clean(files), _Check()
    rows = {n: _table(n, text[n], check) for n in FILES}
    broken = {i.file for i in check.issues}  # a file whose shape is wrong would only cause false alarms elsewhere
    departments = _departments(rows[DEPARTMENTS], check)
    fields = _fields(rows[FIELDS], check)
    categories = _categories(rows[MASTER], departments, fields, check) if not broken & {DEPARTMENTS, FIELDS} else {}
    rules = _local_rules(rows[RULES], categories, departments, check) if not broken & {DEPARTMENTS, FIELDS, MASTER} else {}
    if check.issues:
        raise BadUpdate(check.issues[:MAX_ISSUES])
    return Bundle(files=text, digest=digest(text), categories=categories, departments=departments, local_rules=rules, fields=fields)


def apply_to(base: DomainConfig, bundle: Bundle, version: int) -> DomainConfig:
    """The domain as it is under this version. Officers of departments that the version adds start work with it."""
    officers = {**base.officers, **{k: o for k, o in base.reserve_officers.items() if o.department_id in bundle.departments}}
    return base.model_copy(update={
        "policy_version": version, "policy_digest": bundle.digest, "categories": protect(bundle.categories, base.always_sensitive), "departments": bundle.departments,
        "local_rules": bundle.local_rules, "fields": bundle.fields,
        "officers": {k: o for k, o in officers.items() if o.department_id in bundle.departments}})
