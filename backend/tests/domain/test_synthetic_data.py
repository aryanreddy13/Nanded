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
        assert sum(o.level == 3 for o in officers) == 1, dept  # the head of department, in a file of its own
        officers = [o for o in officers if o.level < 3]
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


def _items():
    return json.loads((ROOT / "data/test/multilingual_complaints.json").read_text(encoding="utf-8"))


def test_test_set_shape():
    d = load_domain("district", ROOT)
    items = _items()
    assert len(items) >= 110
    assert len({i["id"] for i in items}) == len(items)
    langs = Counter(i["lang"] for i in items)
    assert all(langs[l] >= 30 for l in ("mr", "hi", "en"))
    groups = defaultdict(set)
    for i in items:
        assert i["category_id"] in d.categories
        if i["dup_group"]:
            groups[i["dup_group"]].add(i["lang"])
    assert sum(1 for langs_ in groups.values() if len(langs_) >= 2) >= 20
    assert sum(1 for i in items if i["sensitive_expected"]) >= 8
    for i in items:
        c = d.categories[i["category_id"]]
        assert i["sensitive_expected"] == c.sensitive or c.category in d.always_sensitive  # the set follows the CSV; the config may add


def test_every_item_has_english_text_and_known_place():
    d = load_domain("district", ROOT)
    known = {(l.taluka, l.locality) for l in d.localities}
    for i in _items():
        assert i["english_text"].strip(), i["id"]
        assert (i["taluka"], i["locality"]) in known, i["id"]
        assert isinstance(i["day_offset"], int) and i["day_offset"] >= 0


def test_hard_negatives_present_and_consistent():
    """Near misses, same issue elsewhere and stale repeats are never in a dup group, and point at a real group."""
    d = load_domain("district", ROOT)
    items = _items()
    by_group = defaultdict(list)
    for i in items:
        if i["dup_group"]:
            by_group[i["dup_group"]].append(i)
    kinds = Counter()
    for i in items:
        rel = i["relation"]
        if rel is None:
            continue
        kinds[rel["kind"]] += 1
        assert i["dup_group"] is None, i["id"]
        anchor = by_group[rel["of"]][0]
        dept = d.categories[i["category_id"]].responsible_department_id
        anchor_dept = d.categories[anchor["category_id"]].responsible_department_id
        if rel["kind"] == "near_miss":
            assert (i["locality"], dept) == (anchor["locality"], anchor_dept), i["id"]
            assert i["english_text"] != anchor["english_text"]
        elif rel["kind"] == "same_issue_elsewhere":
            assert i["category_id"] == anchor["category_id"] and i["locality"] != anchor["locality"], i["id"]
        elif rel["kind"] == "stale_repeat":
            assert (i["category_id"], i["locality"]) == (anchor["category_id"], anchor["locality"]), i["id"]
            assert i["day_offset"] >= 30
        else:
            raise AssertionError(f"unknown relation {rel}")
    assert kinds["near_miss"] >= 8 and kinds["same_issue_elsewhere"] >= 6 and kinds["stale_repeat"] >= 3


def test_wrong_route_items_name_a_different_real_department():
    d = load_domain("district", ROOT)
    wrong = [i for i in _items() if i["wrong_route"]]
    assert len(wrong) >= 10
    for i in wrong:
        dept = i["wrong_route"]["department_id"]
        assert dept in d.departments, i["id"]
        assert dept != d.categories[i["category_id"]].responsible_department_id, i["id"]
        assert i["wrong_route"]["reason"]
