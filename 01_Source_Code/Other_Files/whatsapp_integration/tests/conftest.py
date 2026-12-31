"""These tests start the real backend, so they must never read the real `.env` or reach a real service."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import testing_guard  # noqa: E402

testing_guard.close()


@pytest.fixture(autouse=True)
def nothing_leaves_this_pc():
    before = len(testing_guard.refused)
    yield
    assert testing_guard.refused[before:] == [], "a test tried to reach a real service"
