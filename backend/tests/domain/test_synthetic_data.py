import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[3]


def _history():
    with (ROOT / "data/district/mock_grievance_history.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def test_roster_size_per_department():
    d = load_domain("district", ROOT)
    by_dept = defaultdict(list)
    for o in d.officers.values():
        by_dept[o.department_id].append(o)
    assert set(by_dept) == set(d.departments)
    for dept, officers in by_dept.items():
        assert 3 <= len(officers) <= 5, dept
        assert sum(1 for o in officers if o.level == 2) == 1, dept


def test_level1_officers_report_to_department_supervisor():
    d = load_domain("district", ROOT)
    for o in d.officers.values():
        if o.level == 1:
            sup = d.officers[o.supervisor_id]
            assert sup.level == 2 and sup.department_id == o.department_id


def test_every_department_taluka_covered():
    d = load_domain("district", ROOT)
    for dept in d.departments.values():
        covered = {t for o in d.officers.values() if o.department_id == dept.department_id and o.level == 1 for t in o.jurisdiction_talukas}
        assert set(dept.jurisdiction_talukas) <= covered, dept.department_id


def test_every_history_locality_has_coords():
    d = load_domain("district", ROOT)
    known = {(l.taluka, l.locality) for l in d.localities}
    for row in _history():
        assert (row["broad_location_taluka"], row["broad_location_locality"]) in known
    assert all(l.synthetic for l in d.localities)


def test_test_set_shape():
    d = load_domain("district", ROOT)
    items = json.loads((ROOT / "data/test/multilingual_complaints.json").read_text(encoding="utf-8"))
    assert len(items) >= 60
    langs = Counter(i["lang"] for i in items)
    assert all(langs[l] >= 20 for l in ("mr", "hi", "en"))
    groups = defaultdict(set)
    for i in items:
        assert i["category_id"] in d.categories
        if i["dup_group"]:
            groups[i["dup_group"]].add(i["lang"])
    assert sum(1 for langs_ in groups.values() if len(langs_) >= 2) >= 12
    assert sum(1 for i in items if i["sensitive_expected"]) >= 6
    for i in items:
        assert i["sensitive_expected"] == d.categories[i["category_id"]].sensitive
