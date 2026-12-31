"""Runs the checks of new complaints (app/core/processing.py) side by side on a few threads.

What is to be done stands in the database, so nothing is lost when a server stops: `sweep` finds what is due, what has to
be tried again and what a stopped server left behind. Any number of servers may do this at once; a check goes to one."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, select

from app.core import processing
from app.db.models import Grievance, ProcessingTask

log = logging.getLogger("nyaya.processing")


class Processor:
    RETRY_S = (2, 15)  # seconds before the second and the third attempt; then a check is given up
    LEASE_S = 180  # longer than any check takes; afterwards another server may take it over
    SWEEP_S = 2

    def __init__(self, app, workers: int):
        self.app, self.engine = app, app.state.engine
        shared = isinstance(self.engine.pool, StaticPool)  # one connection for everybody (a database in memory): one at a time
        self.pool = None if shared or workers < 1 else ThreadPoolExecutor(workers, thread_name_prefix="case-check")
        self.workers = workers
        self._stop = threading.Event()
        self._thread = None

    def open(self) -> "Processor":
        if self.pool:
            self._thread = threading.Thread(target=self._watch, name="case-checks", daemon=True)
            self._thread.start()
        return self

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)  # what was cancelled is still in the database

    def start(self, gid: str) -> None:
        """Begin all checks of a saved complaint. Returns at once."""
        for kind in processing.WORK:
            self._give(gid, kind)

    def run_now(self, gid: str, kind: str) -> None:
        """For a step that takes no model and must not wait for a free worker."""
        self._run(gid, kind)

    def _give(self, gid: str, kind: str) -> None:
        if self.pool is None:
            self._run(gid, kind)
        else:
            try:
                self.pool.submit(self._run, gid, kind)
            except RuntimeError:  # the server is stopping; the next one goes on
                log.info("%s of %s is left for the next start", kind, gid)

    def _run(self, gid: str, kind: str) -> None:
        attempt = None
        try:
            with Session(self.engine) as s:
                attempt = processing.claim(s, gid, kind, datetime.now(timezone.utc), self.LEASE_S)
                if attempt is None:
                    return
                result = processing.WORK[kind](self.app, s, s.get(Grievance, gid))
                processing.finish(s, gid, kind, attempt, result)
        except Exception as e:  # one check never stops another, nor the server
            name = type(e).__name__  # RULE-6: the text of an error may hold what a citizen wrote
            log.warning("%s of %s failed: %s", kind, gid, name)
            if attempt is not None:
                self._failed(gid, kind, attempt, name)

    def _failed(self, gid: str, kind: str, attempt: int, error: str) -> None:
        try:
            with Session(self.engine) as s:
                tries = s.get(ProcessingTask, (gid, kind)).tries
                wait = self.RETRY_S[tries - 1] if tries <= len(self.RETRY_S) else None
                if wait is None and kind == "assignment":
                    processing.to_a_person(self.app, s, s.get(Grievance, gid), error)
                again = datetime.now(timezone.utc) + timedelta(seconds=wait) if wait is not None else None
                if processing.fail(s, gid, kind, attempt, error, again) and wait == 0:
                    self._give(gid, kind)
        except Exception:  # the lease ends by itself and the check is taken up again
            log.exception("the failure of %s of %s could not be recorded", kind, gid)

    def sweep(self) -> int:
        with Session(self.engine) as s:
            todo = processing.due(s, datetime.now(timezone.utc), 4 * max(1, self.workers))
        for gid, kind in todo:
            self._give(gid, kind)
        return len(todo)

    def _watch(self) -> None:
        while not self._stop.wait(self.SWEEP_S):
            try:
                self.sweep()
            except Exception:
                log.exception("looking for open checks failed")

    def wait(self, gid: str, timeout_s: float = 30) -> bool:
        """Until every check of the case has ended, one way or the other. For scripts and tests."""
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            with Session(self.engine) as s:
                if s.exec(select(ProcessingTask.kind).where(ProcessingTask.grievance_id == gid, ProcessingTask.state.in_(("queued", "running")))).first() is None:
                    return True
            time.sleep(0.005)
        return False
