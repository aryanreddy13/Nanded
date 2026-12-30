"""FastAPI application factory."""
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session

from app.api import emergency, admin, alerts, audit, auth, callback, catalog, escalations, grievances, handover, hotspots_ext06, incidents, insights, intake, ivr, officers, policy, review, schemes, security, same_problem, sevak, tasks, taluka, temp_state, verification, work_orders
from app.auth import LoginThrottle
from app.citizen_auth import CodeLimits, get_verifier
from app.callback import CallbackService
from app.config import Settings, get_settings
from app.core.handover import HandoverError
from app.core.rework import restore
from app.core.same_problem import SameError
from app.core.tasks import TaskError
from app.db.seed import seed_if_needed
from app.db.session import get_engine, init_db
from app.db.to_departments import migrate
from app.domain.loader import load_domain
from app.ledger import chain as ledger_chain
from app.privacy.redact import allowlist_from_domain, redact, set_place_allowlist


def load_decision_core(state, settings: Settings, engine) -> None:
    """Case memory, auditor calibration and FCAW profiles for the active domain."""
    from app.core.auditor import ConformalCalibrator
    from app.core.fcaw.profiles import load_profiles
    from app.core.models.case_memory_store import load_or_build

    state.case_memory = load_or_build(state.domain, settings, engine)
    state.calibrator = ConformalCalibrator.load(settings.repo_root / "config" / state.domain.name / "auditor_calibration.json")
    state.profiles, state.tiers = load_profiles(settings.repo_root / settings.fcaw_profile_path)
    state.delay_model = fit_delay_model(engine)


def fit_delay_model(engine):
    """KM delay model on the seeded history (open cases censored at the history snapshot date, the last
    submission). Cheap (numpy), so it is refit at startup and always matches the CSVs in use;
    scripts/train_delay.py reports its holdout concordance."""
    from sqlmodel import select

    from app.core.models.delay import DelayModel, cases_from_history
    from app.db.models import HistoricalCase

    with Session(engine) as s:
        rows = list(s.exec(select(HistoricalCase)))
    if not rows:
        return None
    return DelayModel().fit(cases_from_history(rows, max(r.submission_date for r in rows)))


def _build_llm(settings: Settings):
    from app.llm.base import UnavailableLLM
    from app.llm.factory import get_llm

    try:
        return get_llm(settings)
    except Exception as e:  # missing key or SDK: run, but words and earlier cases choose the department, or the supervisor
        return UnavailableLLM(f"LLM provider not available: {type(e).__name__}")


def create_app(settings: Settings | None = None, seed: bool = False, llm=None) -> FastAPI:
    settings = settings or get_settings()
    if settings.hmac_secret in ("", "change-me"):
        raise RuntimeError("HMAC_SECRET is unset or the placeholder; set a long random value in .env")
    ledger_chain.set_redactor(lambda text: redact(text).text)  # RULE-6: ledger text is redacted

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = get_engine(settings)
        init_db(engine)
        restore(engine)  # cases reopened before rework deadlines existed
        app.state.engine = engine
        app.state.domain = load_domain(settings.domain, settings.repo_root)
        migrate(engine, app.state.domain)  # databases from when single officers had logins
        set_place_allowlist(allowlist_from_domain(app.state.domain))
        app.state.llm = llm or _build_llm(settings)
        from app.voice.factory import get_voice_bundle

        app.state.voice = get_voice_bundle(settings, app.state.llm)
        from app.notify.emergency import get_mailer

        app.state.mailer = get_mailer(settings)
        from app.notify.case_report import get_reporter, retry_failed

        app.state.reporter = get_reporter(settings)
        retry_failed(engine)
        from app.notify.confidential import get_confidential_mailer

        app.state.confidential_mailer = get_confidential_mailer(settings)
        from app.notify.pager import get_pager

        app.state.pager = get_pager(settings)
        from app.vision.factory import get_vision

        app.state.vision = get_vision(settings)
        if app.state.vision:
            threading.Thread(target=app.state.vision.warm, name="vision-warm", daemon=True).start()
        seed_if_needed(engine, app.state.domain, force=seed)  # BEFORE building case memory, or the index would be empty
        load_decision_core(app.state, settings, engine)
        from app.rules.cache import get_cache
        from app.rules.store import RuleStore

        from app.temp_state import get_temp_store

        app.state.temp_state = get_temp_store(settings.redis_url)
        app.state.taluka_maps = {}  # app/api/taluka.py
        app.state.rules = RuleStore(app.state, engine, get_cache(settings.redis_url, settings.policy_cache_ttl_s))
        app.state.rules.start()
        app.state.rules.cache.listen(app.state.rules.on_change)
        from app.jobs.clock import OffsetClock, SystemClock
        from app.jobs.scheduler import start_scheduler

        app.state.clock = OffsetClock() if settings.demo_mode else SystemClock()  # demo may jump forward
        from app.notify.graph import NotifyDispatcher

        app.state.notify_dispatcher = NotifyDispatcher(engine).start()
        from app.jobs.processor import Processor

        app.state.draft_counts = {}
        app.state.processor = Processor(app, settings.processing_workers).open()
        watchdog = start_scheduler(app)
        yield
        app.state.processor.close()
        app.state.rules.cache.close()
        if watchdog:
            watchdog.stop()
        if app.state.notify_dispatcher:
            app.state.notify_dispatcher.stop()
        engine.dispose()

    from app.agents.sevak import SevakThrottle

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.settings = settings
    app.state.login_throttle = LoginThrottle()
    app.state.sevak_throttle = SevakThrottle()
    app.state.verifier, app.state.code_limits = get_verifier(settings), CodeLimits()
    app.state.callback = CallbackService(settings.sarvam_config_path, settings.callback_store_path)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(TaskError)
    def refused(_: Request, e: TaskError) -> JSONResponse:
        return JSONResponse({"detail": e.detail}, e.status)

    @app.exception_handler(HandoverError)
    def not_moved(_: Request, e: HandoverError) -> JSONResponse:
        return JSONResponse({"detail": {"rule_id": e.rule, "message": e.message}}, e.status)

    @app.exception_handler(SameError)
    def not_joined(_: Request, e: SameError) -> JSONResponse:
        return JSONResponse({"detail": {"rule_id": e.rule, "message": e.message}}, e.status)

    @app.get("/health")
    def health() -> dict:
        domain = getattr(app.state, "domain", None)
        return {"status": "ok", "app": settings.app_name, "domain": domain.name if domain else settings.domain,
                "photo_check": getattr(app.state, "vision", None) is not None}

    for module in (auth, catalog, audit, admin, policy, officers, escalations, grievances, same_problem, handover, intake, schemes, sevak, work_orders, review, tasks, verification, security, taluka, temp_state, hotspots_ext06, incidents, alerts, insights, ivr, emergency, callback):
        app.include_router(module.router)
    app.include_router(intake.tts_router)
    return app


# ASGI entry point: uvicorn app.main:app
app = create_app()
