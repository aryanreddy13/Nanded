"""FastAPI application factory."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlmodel import Session

from app.api import admin, alerts, audit, catalog, grievances, incidents, insights, intake, ivr, review, work_orders
from app.config import Settings, get_settings
from app.db.seed import needs_reseed, seed_domain
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.ledger import chain as ledger_chain
from app.privacy.redact import allowlist_from_domain, redact, set_place_allowlist


def create_app(settings: Settings | None = None, seed: bool = False) -> FastAPI:
    settings = settings or get_settings()
    if settings.hmac_secret in ("", "change-me"):
        raise RuntimeError("HMAC_SECRET is unset or the placeholder; set a long random value in .env")
    ledger_chain.set_redactor(lambda text: redact(text).text)  # RULE-6: ledger text is redacted

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = get_engine(settings)
        init_db(engine)
        app.state.engine = engine
        app.state.domain = load_domain(settings.domain, settings.repo_root)
        set_place_allowlist(allowlist_from_domain(app.state.domain))
        with Session(engine) as s:
            if seed or needs_reseed(s, app.state.domain):
                seed_domain(s, app.state.domain)
        yield
        engine.dispose()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        domain = getattr(app.state, "domain", None)
        return {"status": "ok", "app": settings.app_name, "domain": domain.name if domain else settings.domain}

    for module in (catalog, audit, admin, grievances, intake, work_orders, review, incidents, alerts, insights, ivr):
        app.include_router(module.router)
    return app


# ASGI entry point: uvicorn app.main:app
app = create_app()
