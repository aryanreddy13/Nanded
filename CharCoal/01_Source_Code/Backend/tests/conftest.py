import pytest

import testing_guard

# Tests never touch real services: override anything .env might provide.
testing_guard.close()


@pytest.fixture(autouse=True)
def checks_finish_first(request, monkeypatch):
    """The checks after a submission run side by side as on a real server, but the request waits for them, so that a test
    can look at the result. Tests marked `background` see it as a citizen does."""
    from app.jobs.processor import Processor

    monkeypatch.setattr(Processor, "RETRY_S", (0, 0))
    if request.node.get_closest_marker("background"):
        return
    start = Processor.start

    def start_and_wait(self, gid):
        start(self, gid)
        self.wait(gid)

    monkeypatch.setattr(Processor, "start", start_and_wait)


@pytest.fixture(autouse=True)
def nothing_leaves_this_pc():
    before = len(testing_guard.refused)
    yield
    assert testing_guard.refused[before:] == [], "a test tried to reach a real service"


@pytest.fixture
def supervisor_first(monkeypatch):
    """The other setting of `closure.approval`: a senior officer sees what the checks do not pass before the citizen is asked."""
    monkeypatch.setattr("app.core.closure_flow.citizen_first", lambda domain: False)
