"""All 24,000 supplied cases: the app's rules against the README's, read independently (scripts/check_policy_cases.py,
which also puts the OPEN ones through a real activation)."""
import importlib.util

import pytest

from app.domain.loader import load_domain
from app.rules.bundle import apply_to, read
from tests.rules.helpers import ROOT, SUPPLIED, files

spec = importlib.util.spec_from_file_location("check_policy_cases", ROOT / "scripts" / "check_policy_cases.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


@pytest.mark.parametrize("version", ["V2", "V3", "V4"])
def test_every_supplied_case(version):
    rules, readme = apply_to(load_domain("district", ROOT), read(files(version)), int(version[1:])), check.Readme(SUPPLIED / version)
    cases = check.table(SUPPLIED / version / "policy_cases.csv")
    wrong = [c["test_id"] for c in cases if check.with_office(readme.expect(c), rules, c) != check.of_app(rules, c)]
    assert len(cases) == 8000 and wrong == []
