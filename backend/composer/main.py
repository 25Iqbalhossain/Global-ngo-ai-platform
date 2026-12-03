"""FastAPI entrypoint:  uvicorn app.main:app --reload"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from composer.api.routes import router
from composer.config import ROOT, Settings, get_settings
from composer.core.engine import Engine
from composer.db.database import Database


class UTF8JSONResponse(JSONResponse):
    """Declare the charset: Windows PowerShell 5.1 (Invoke-RestMethod) and some older clients otherwise
    decode the Bangla in responses as Latin-1."""
    media_type = "application/json; charset=utf-8"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = Engine(Database(settings.database_url, settings.query_timeout_ms), settings)
        yield
        app.state.engine.db.engine.dispose()

    app = FastAPI(
        title="NGO Report Composer API",
        version="1.0.0",
        description="Bangla/English text → report. Rule-based parser + semantic layer + SQL. Optional LLM fallback (LLM_ENABLED, off by default).",
        lifespan=lifespan,
        default_response_class=UTF8JSONResponse,
    )
    app.state.settings = settings
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                       allow_methods=["GET", "POST"], allow_headers=["*"])
    app.include_router(router)
    # Standalone mode only: serve the original single-page UI if it ships next to the backend
    # (legacy-frontends/composer-frontend). The unified platform never mounts this; its React app replaces it.
    legacy_ui = ROOT.parent / "legacy-frontends" / "composer-frontend"
    if settings.serve_frontend and legacy_ui.is_dir():
        app.mount("/", StaticFiles(directory=legacy_ui, html=True), name="frontend")
    return app


app = create_app()
