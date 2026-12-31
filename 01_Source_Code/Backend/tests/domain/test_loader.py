import csv
import shutil
from pathlib import Path

import pytest

from app.domain.loader import DomainConfigError, load_domain

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "district"


def _copy_domain(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "data" / "district", tmp_path / "data" / "district")
    return tmp_path


def _edit_csv(path: Path, row_index: int, field: str, value: str) -> None:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    fields = list(rows[0].keys())
    rows[row_index][field] = value
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def test_district_counts():
    d = load_domain("district", ROOT)
    assert len(d.categories) == 30
    assert len(d.departments) == 20


def test_flags_come_from_csv_and_the_config_only_adds_whole_categories():
    with (DATA / "grievance_category_master.csv").open(encoding="utf-8-sig") as f:
        expected = {r["category_id"] for r in csv.DictReader(f) if r["sensitive"].strip().lower() == "true"}
    d = load_domain("district", ROOT)
    added = {c.category_id for c in d.categories.values() if c.category in d.always_sensitive}
    assert {c.category_id for c in d.categories.values() if c.sensitive} == expected | added and added - expected
    assert expected  # the CSV does flag some categories


@pytest.mark.parametrize("bad", ["yes", "", "1"])
def test_bad_sensitive_flag_refuses_load(tmp_path, bad):
    root = _copy_domain(tmp_path)
    _edit_csv(root / "data/district/grievance_category_master.csv", 3, "sensitive", bad)
    with pytest.raises(DomainConfigError) as exc:
        load_domain("district", root)
    assert "sensitive" in str(exc.value)
    assert "row 5" in str(exc.value)  # header is line 1, row index 3 is line 5


def test_whitespace_true_parses(tmp_path):
    root = _copy_domain(tmp_path)
    _edit_csv(root / "data/district/grievance_category_master.csv", 0, "sensitive", " TRUE ")
    d = load_domain("district", root)
    first = sorted(d.categories)[0]
    assert d.categories[first].sensitive is True


def test_dangling_department_refuses_load(tmp_path):
    root = _copy_domain(tmp_path)
    _edit_csv(root / "data/district/grievance_category_master.csv", 0, "responsible_department_id", "D999")
    with pytest.raises(DomainConfigError, match="D999"):
        load_domain("district", root)


def test_jurisdiction_parsing():
    d = load_domain("district", ROOT)
    talukas = d.departments["D001"].jurisdiction_talukas
    assert len(talukas) == 16
    assert talukas[0] == "Nanded"


def test_unknown_domain_raises():
    with pytest.raises(DomainConfigError):
        load_domain("nowhere", ROOT)


def test_short_row_fails_with_clear_message(tmp_path):
    root = _copy_domain(tmp_path)
    path = root / "data/district/department_directory.csv"
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    lines[3] = "D003,Short Row Department"  # trailing columns missing
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(DomainConfigError) as e:
        load_domain("district", root)
    assert "department_directory.csv" in str(e.value) and "row 4" in str(e.value) and "column" in str(e.value)


def test_category_missing_column_named(tmp_path):
    root = _copy_domain(tmp_path)
    path = root / "data/district/grievance_category_master.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    fields = [k for k in rows[0] if k != "sla_days"]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(DomainConfigError, match="column 'sla_days'"):
        load_domain("district", root)
