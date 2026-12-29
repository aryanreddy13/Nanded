"""An update is checked as a whole: each problem is named with its file, row and column."""
import pytest

from app.domain.loader import load_domain
from app.rules.bundle import DEPARTMENTS, FIELDS, MASTER, RULES, BadUpdate, apply_to, read
from tests.rules.helpers import ROOT, broken, files


@pytest.mark.parametrize("version,cats,rules,fields", [("V2", 40, 160, 4), ("V3", 50, 200, 6), ("V4", 60, 240, 8)])
def test_the_supplied_updates_are_valid(version, cats, rules, fields):
    b = read(files(version))
    assert (len(b.categories), len(b.local_rules), len(b.fields), len(b.departments)) == (cats, rules, fields, 28)
    assert read({k: v.replace("\n", "\r\n").encode("utf-8-sig") for k, v in files(version).items()}).digest == b.digest


@pytest.mark.parametrize("name,row,column,says", [
    ("duplicate_id.csv", 52, "category_id", "C001 is listed twice"),
    ("unknown_department.csv", 9, "responsible_department_id", "D999"),
    ("unknown_field.csv", 8, "required_fields", "'floor_number'"),
    ("unsafe_closure.csv", 18, "auto_resolution_allowed", "C017 is protected")])
def test_each_supplied_broken_file_is_explained(name, row, column, says):
    with pytest.raises(BadUpdate) as e:
        read(broken(name))
    assert [(i.file, i.row, i.column) for i in e.value.issues] == [(MASTER, row, column)] and says in e.value.issues[0].message


def change(version, name, old, new):
    f = files(version)
    assert old in f[name]
    return {**f, name: f[name].replace(old, new, 1)}


@pytest.mark.parametrize("bad,column", [
    (change("V2", RULES, "C001,Bhokar,D001,3", "C001,Bhokar,D001,0"), "sla_days"),
    (change("V2", RULES, "C001,Bhokar,D001,3", "C001,Bhokar,D001,-2"), "sla_days"),
    (change("V2", RULES, "C001,Bhokar,D001,3", "C001,Bhokar,D001,soon"), "sla_days"),
    (change("V2", RULES, "C001,Bhokar,D001", "C999,Bhokar,D001"), "category_id"),
    (change("V2", RULES, "C001,Bhokar,D001", "C001,Atlantis,D001"), "taluka"),
    (change("V2", RULES, "C001,Bhokar,D001,3,False", "C001,Bhokar,D001,3,maybe"), "require_review"),
    (change("V2", FIELDS, "1..500", "500..1"), "constraint"),
    (change("V2", FIELDS, "single|street|area", "single"), "constraint"),
    (change("V2", FIELDS, "boolean", "yesno"), "type"),
    (change("V2", DEPARTMENTS, "MOCK-WEBHOOK-D001", "https://real.example"), "mock_webhook_id"),
    (change("V4", MASTER, "12|6", "12|0"), "escalation_hours"),
    (change("V3", MASTER, "before_after", "hearsay"), "evidence_mode"),
    (change("V2", MASTER, "required_fields", "surprise"), "required_fields")])
def test_wrong_values_are_refused(bad, column):
    with pytest.raises(BadUpdate) as e:
        read(bad)
    assert column in [i.column for i in e.value.issues]


def test_a_missing_file_or_a_torn_row_is_refused():
    f = files("V2")
    with pytest.raises(BadUpdate, match="needs all four"):
        read({k: v for k, v in f.items() if k != FIELDS})
    with pytest.raises(BadUpdate, match="cells"):
        read({**f, RULES: f[RULES] + "C002,Loha\n"})


def test_all_problems_are_listed_at_once():
    f = change("V2", RULES, "C001,Bhokar,D001,3", "C001,Bhokar,D404,0")
    with pytest.raises(BadUpdate) as e:
        read(f)
    assert {i.column for i in e.value.issues} == {"department_id", "sla_days"}


def test_a_local_rule_changes_department_and_deadline_but_no_protection():
    base = load_domain("district", ROOT)
    d = apply_to(base, read(files("V2")), 2)
    assert (base.rule("C001", "Nanded").responsible_department_id, base.rule("C001", "Nanded").sla_days) == ("D001", 5)
    assert (d.rule("C001", "Nanded").responsible_department_id, d.rule("C001", "Nanded").sla_days) == ("D021", 4)
    here = d.rule("C001", "Bhokar")
    assert (here.responsible_department_id, here.sla_days, here.responsible_department) == ("D001", 3, "Public Works Department")
    for (cid, tal), _ in d.local_rules.items():
        a, b = d.categories[cid], d.rule(cid, tal)
        assert (a.sensitive, a.identity_hiding, a.auto_resolution_allowed) == (b.sensitive, b.identity_hiding, b.auto_resolution_allowed)
    assert d.rule("C999", "Nanded") is None
    assert "D021-O1" in d.officers and "D021-O1" not in base.officers
