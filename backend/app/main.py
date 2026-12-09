"""FastAPI application factory."""
from fastapi import FastAPI

from app.config import Settings, get_settings
from app.ledger import chain as ledger_chain
from app.privacy.redact import redact


def create_app(settings: Settings | None = None, seed: bool = False) -> FastAPI:
    settings = settings or get_settings()
    ledger_chain.set_redactor(lambda text: redact(text).text)  # RULE-6: ledger text is redacted
    app = FastAPI(title=settings.app_name)
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "app": settings.app_name, "domain": settings.domain}

    return app
