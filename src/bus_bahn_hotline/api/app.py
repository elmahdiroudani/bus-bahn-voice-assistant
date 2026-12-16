"""FastAPI application factory.

Run with: ``uvicorn --factory bus_bahn_hotline.api.app:create_app``
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from bus_bahn_hotline.api import health, voice
from bus_bahn_hotline.config import Settings, get_settings
from bus_bahn_hotline.db.engine import create_engine
from bus_bahn_hotline.logging_setup import configure_logging

STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "static"

DISCLAIMER = (
    "Independent portfolio demonstration. Not an official service of, and not endorsed by, "
    "BOGESTRA, DSW21, Ruhrbahn or VRR."
)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = create_engine(resolved)
        app.state.settings = resolved
        app.state.engine = engine
        try:
            yield
        finally:
            await engine.dispose()

    is_production = resolved.app_env == "production"
    app = FastAPI(
        title="Bus & Bahn Hotline",
        description=DISCLAIMER,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )
    app.include_router(health.router)
    app.include_router(voice.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    return app
