"""FastAPI application factory."""
from fastapi import FastAPI

from app.config import Settings, get_settings


def create_app(settings: Settings | None = None, seed: bool = False) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=settings.app_name)
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "app": settings.app_name, "domain": settings.domain}

    return app
