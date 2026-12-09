"""FastAPI application factory."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlmodel import Session, func, select

from app.api import admin, alerts, audit, catalog, grievances, incidents, insights, intake, ivr, review, work_orders
from app.config import Settings, get_settings
from app.db.models import HistoricalCase
from app.db.seed import seed_domain
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.ledger import chain as ledger_chain
from app.privacy.redact import redact


def create_app(settings: Settings | None = None, seed: bool = False) -> FastAPI:
    settings = settings or get_settings()
    ledger_chain.set_redactor(lambda text: redact(text).text)  # RULE-6: ledger text is redacted

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = get_engine(settings)
        init_db(engine)
        app.state.engine = engine
        app.state.domain = load_domain(settings.domain, settings.repo_root)
        with Session(engine) as s:
            empty = s.exec(select(func.count()).select_from(HistoricalCase)).one() == 0
            if seed or empty:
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
