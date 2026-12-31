"""Background watchdog: runs run_tick every `watchdog.interval_s` (domain.yaml) on a daemon thread.
Plain threading, so APScheduler stays optional (plan Decision 4). Off unless WATCHDOG_ENABLED=true."""
import logging
import threading

from sqlmodel import Session

from app.jobs.watchdog import run_tick
from app.notify.case_report import send_due
from app.notify.channels import Notifier

log = logging.getLogger(__name__)
_tick_lock = threading.Lock()  # the background thread and POST /api/admin/watchdog/tick never tick at once


def tick_once(app):
    st = app.state
    if hasattr(st, "rules"):
        st.rules.current()
    with _tick_lock, Session(st.engine) as s:
        report = run_tick(s, st.domain, st.clock, Notifier.mock(s), getattr(st, "delay_model", None))
    if hasattr(st, "rules"):
        from app.rules.activate import catch_up

        catch_up(st.rules)
    dispatcher = getattr(st, "notify_dispatcher", None)
    if dispatcher is not None:
        dispatcher.dispatch_once(now_fn=st.clock.now)
    send_due(app)  # cases closed by this tick, and reports that failed earlier
    return report


class WatchdogThread:
    def __init__(self, app, interval_s: float):
        self.app, self.interval_s = app, max(0.05, float(interval_s))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sla-watchdog", daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                tick_once(self.app)
            except Exception:  # never kill the loop; the next tick retries
                log.exception("watchdog tick failed")
            self._stop.wait(self.interval_s)

    def start(self) -> "WatchdogThread":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def start_scheduler(app) -> WatchdogThread | None:
    settings = app.state.settings
    if not settings.watchdog_enabled:
        return None
    interval = settings.watchdog_interval_s or app.state.domain.watchdog.interval_s
    log.info("SLA watchdog every %ss", interval)
    return WatchdogThread(app, interval).start()
