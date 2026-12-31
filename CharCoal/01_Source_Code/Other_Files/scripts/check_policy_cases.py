"""Run the supplied policy test cases (8,000 for each version) against the app and against the README's rules, read here a
second time straight from the CSV files, without any code of the app. Uses a private database in memory of its own; no
model is called and nothing is imported into the real one.

Usage: backend/.venv/Scripts/python scripts/check_policy_cases.py [V2 V3 V4]"""
import csv
import json
import sys
import tempfile
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPLIED = ROOT / "new files"
sys.path.insert(0, str(ROOT / "backend"))


def table(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class Readme:
    """The rules of `new files/README.txt`, and nothing else."""

    def __init__(self, folder: Path):
        self.master = {r["category_id"]: r for r in table(folder / "grievance_category_master.csv")}
        self.local = {(r["category_id"], r["taluka"]): r for r in table(folder / "local_rules.csv")}
        self.fields = {r["field_id"]: r for r in table(folder / "fields.csv")}

    def valid(self, field: str, value) -> bool:
        kind, limit = self.fields[field]["type"], self.fields[field]["constraint"]
        if kind == "text":
            return isinstance(value, str) and value.strip() != ""
        if kind == "integer":
            low, high = limit.split("..")
            return type(value) is int and int(low) <= value <= int(high)
        if kind == "boolean":
            return value is True or value is False
        return isinstance(value, str) and value in limit.split("|")

    def expect(self, case: dict) -> dict:
        m = self.master[case["category_id"]]
        loc = self.local.get((case["category_id"], case["taluka"]))
        answers = json.loads(case["answers_json"])
        hours = (m.get("escalation_hours") or "24|12").split("|")
        return {
            "department": loc["department_id"] if loc else m["responsible_department_id"],
            "due": (date.fromisoformat(case["submitted_on"]) + timedelta(days=int(loc["sla_days"] if loc else m["sla_days"]))).isoformat(),
            "review": m["sensitive"] == "True" or m["identity_hiding"] == "True" or m["auto_resolution_allowed"] == "False" or bool(loc and loc["require_review"] == "True"),
            "identity_hidden": m["sensitive"] == "True" or m["identity_hiding"] == "True",
            "ask": [f for f in m["required_fields"].split("|") if f and not self.valid(f, answers.get(f))],
            "evidence": m.get("evidence_mode") or None,
            "escalation": [int(h) for h in hours]}


def with_office(expected: dict, domain, case: dict) -> dict:
    """The README's answer, plus what this office adds to it: categories in `always_sensitive` (domain.yaml) are protected."""
    added = domain.categories[case["category_id"]].category in domain.always_sensitive
    return {**expected, "review": True, "identity_hidden": True} if added else expected


def of_app(domain, case: dict) -> dict:
    from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
    from app.db.models import GrievanceStatus
    from app.rules.questions import open_questions

    rule = domain.rule(case["category_id"], case["taluka"])
    close = evaluate(ProposedAction(kind=ActionKind.PROVISIONAL_CLOSE, actor="AI_SYSTEM", grievance_id="x", confidence=1.0),
                     PolicyContext(category=rule, status=GrievanceStatus.IN_PROGRESS, closure_risk_tier="Low"))
    return {"department": rule.responsible_department_id, "due": (date.fromisoformat(case["submitted_on"]) + timedelta(days=rule.sla_days)).isoformat(),
            "review": not close.allowed, "identity_hidden": rule.sensitive or rule.identity_hiding, "ask": open_questions(domain, rule, json.loads(case["answers_json"])),
            "evidence": rule.evidence_mode, "escalation": list(rule.escalation_hours or (24, 12))}


def run(version: str) -> dict:
    """NEW cases: the rules as a new complaint meets them. OPEN cases: saved as V1 left them, then the update is applied
    to them for real, and what is in the database afterwards is compared."""
    from sqlmodel import Session, select

    from app.config import Settings
    from app.db.models import Grievance, GrievanceStatus
    from app.ledger import chain
    from app.main import create_app
    from app.rules.activate import activate
    from app.rules.questions import open_questions

    cases, readme, n = table(SUPPLIED / version / "policy_cases.csv"), Readme(SUPPLIED / version), int(version[1:])
    files = lambda v: {p: (SUPPLIED / v / p).read_bytes() for p in ("grievance_category_master.csv", "department_directory.csv", "local_rules.csv", "fields.csv")}  # noqa: E731
    wrong, count = [], Counter()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        settings = Settings(database_url=f"sqlite:///{Path(tmp) / 'cases.db'}", hmac_secret="check", llm_provider="fake", embedder="hash", redis_url=None,
                            watchdog_enabled=False, vision_provider="off")
        app = create_app(settings, seed=True)
        from fastapi.testclient import TestClient

        with TestClient(app):
            store, opened = app.state.rules, [c for c in cases if c["state"] == "OPEN"]
            v1 = store.current()
            with Session(app.state.engine) as s:
                for v in range(2, n):  # the versions before it, while there is no case yet
                    activate(store, s, v, files(f"V{v}"), "SUPERVISOR")
                for c in opened:
                    rule, at = v1.rule(c["category_id"], c["taluka"]), datetime.fromisoformat(c["submitted_on"] + "T06:00:00+00:00")
                    s.add(Grievance(id=c["test_id"], domain=v1.name, category_id=c["category_id"], department_id=rule.responsible_department_id,
                                    description=c["complaint_text"], description_redacted=c["complaint_text"], language="en", taluka=c["taluka"], locality=c["locality"],
                                    priority="MEDIUM", priority_score=0.5, sensitive=rule.sensitive, identity_hiding=rule.identity_hiding,
                                    status=GrievanceStatus.HUMAN_REVIEW, submitted_at=at, due_at=at + timedelta(days=rule.sla_days), policy_version=1,
                                    answers_json=c["answers_json"]))
                s.commit()
                t = time.perf_counter()
                out = activate(store, s, n, files(version), "SUPERVISOR")
                took = time.perf_counter() - t
                rules = store.current()
                saved = {g.id: g for g in s.exec(select(Grievance)).all()}
                ledger_ok = chain.verify(s).ok
        for c in cases:
            want, got = with_office(readme.expect(c), rules, c), of_app(rules, c)
            count["office"] += want != readme.expect(c)
            count[c["state"]] += 1
            if c["state"] == "OPEN":
                g = saved[c["test_id"]]
                got |= {"department": g.department_id, "due": g.due_at.date().isoformat(), "ask": open_questions(rules, rules.rule(g.category_id, g.taluka), json.loads(g.answers_json))}
                # a case that was protected before stays protected, also where the new master would not ask for it
                was = v1.rule(c["category_id"], c["taluka"])
                want["identity_hidden"] = want["identity_hidden"] or was.sensitive or was.identity_hiding
                got["identity_hidden"] = g.sensitive or g.identity_hiding
                if g.submitted_at.date().isoformat() != c["submitted_on"] or g.description != c["complaint_text"]:
                    wrong.append((c["test_id"], "the original record changed"))
            count["ask"] += bool(want["ask"])
            count["review"] += want["review"]
            if want != got:
                wrong.append((c["test_id"], {k: (want[k], got[k]) for k in want if want[k] != got[k]}))
        app.state.engine.dispose()
    return {"version": version, "cases": len(cases), "new": count["NEW"], "open": count["OPEN"], "need_answers": count["ask"], "need_review": count["review"],
            "office": count["office"], "wrong": wrong, "open_changed": out["cases_changed"], "seconds": round(took, 1), "ledger_ok": ledger_ok}


if __name__ == "__main__":
    bad = 0
    for v in sys.argv[1:] or ["V2", "V3", "V4"]:
        r = run(v)
        bad += len(r["wrong"]) + (not r["ledger_ok"])
        print(f"{v}: {r['cases'] - len(r['wrong'])} of {r['cases']} cases agree ({r['new']} new, {r['open']} open); {r['need_answers']} need an answer, "
              f"{r['need_review']} need a person ({r['office']} cases only because of always_sensitive); activation changed {r['open_changed']} open cases in {r['seconds']} s; audit chain {'intact' if r['ledger_ok'] else 'BROKEN'}")
        for w in r["wrong"][:5]:
            print("   ", *w)
    sys.exit(bool(bad))
