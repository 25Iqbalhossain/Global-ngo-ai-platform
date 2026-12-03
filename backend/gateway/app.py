"""Application factory for the Global NGO AI Assistance Platform.

    uvicorn main:app --host 0.0.0.0 --port 8000        (from backend/)
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from composer.main import UTF8JSONResponse
from gateway import __version__
from gateway.adapters.web_search import build_provider
from gateway.agents.analytics import AnalyticsAgent
from gateway.agents.knowledge import KnowledgeAgent
from gateway.agents.ngo import NgoAgent
from gateway.agents.web import WebResearchAgent
from gateway.api import (legacy, v1_agents, v1_ai, v1_analytics, v1_conversations, v1_knowledge, v1_system, v1_saas, v1_operations, v1_weather)
from gateway.config import PlatformSettings, get_platform_settings
from gateway.errors import GatewayError
from gateway.orchestrator.intent import IntentClassifier
from gateway.orchestrator.orchestrator import AgentOrchestrator
from gateway.platform_db import PlatformDB
from gateway.services import Services
from ngoab.auth.dependencies import auth_service
from ngoab.utils.logger import logger

_PLACEHOLDER_PASSWORDS = {"", "change_this_to_a_strong_password", "admin", "password", "admin123"}


def _bootstrap_admin(settings: PlatformSettings) -> None:
    """Create the first administrator from env if it does not exist. Never overwrites an existing account."""
    user, pw = settings.default_admin_username.strip(), settings.default_admin_password.strip()
    if not user or not pw:
        raise RuntimeError("DEFAULT_ADMIN_USERNAME and DEFAULT_ADMIN_PASSWORD are required (see backend/.env.example).")
    if settings.is_production and pw in _PLACEHOLDER_PASSWORDS:
        raise RuntimeError("Refusing to start in production with a placeholder DEFAULT_ADMIN_PASSWORD.")
    if auth_service.db.create_user_if_absent(user, auth_service.hash_password(pw), "admin"):
        logger.info(f"[Gateway] Bootstrapped administrator '{user}'.")


def _check_production_secrets(settings: PlatformSettings) -> None:
    if not settings.is_production:
        return
    first = settings.secrets_key.split(",")[0].strip()          # the first key is the one that encrypts
    if first in ("", "development-only-change-me") or len(first) < 32:
        raise RuntimeError("Refusing to start in production: set SECRETS_KEY to a random value of at least 32 characters. "
                           "To keep old connection secrets readable use SECRETS_KEY=<new>,<old>.")


def _repair_memberships(db: PlatformDB) -> None:
    for member in db.list_members(1):
        if member["role"] == "owner":
            db.repair_default_owner(member["username"], auth_service.db.get_role(member["username"]) or "user")


def create_app(settings: PlatformSettings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_platform_settings()
    holder: dict = {"services": services}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = holder["services"]
        if svc is None:
            svc = Services(settings, PlatformDB(settings.platform_db_path))
            holder["services"] = svc
        svc.web_search = svc.web_search or build_provider(settings)
        _check_production_secrets(settings)
        _bootstrap_admin(settings)
        _repair_memberships(svc.db)
        _wire(app, svc)
        logger.info(f"[Gateway] {settings.platform_name} v{__version__} starting (env={settings.app_env}).")
        await svc.start()
        try:
            yield
        finally:
            await svc.stop()
            logger.info("[Gateway] stopped.")

    app = FastAPI(
        title=settings.platform_name, version=__version__, lifespan=lifespan, default_response_class=UTF8JSONResponse,
        description="One API for Knowledge (RAG), Analytics (deterministic read-only reports) and Web research agents.",
    )
    if services is not None:                       # tests: wire immediately so routes work without lifespan
        services.web_search = services.web_search or build_provider(settings)
        _wire(app, services)

    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def access_log_and_headers(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.endswith("/health/live"):
            logger.info(f"[HTTP] {request.method} {request.url.path} -> {response.status_code} "
                        f"({(time.perf_counter() - t0) * 1000:.0f} ms)")
        return response

    @app.exception_handler(GatewayError)
    async def gateway_error(_: Request, exc: GatewayError):
        return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        logger.opt(exception=exc).error("[Gateway] unhandled error")
        return JSONResponse({"detail": "Internal server error", "code": "internal_error"}, status_code=500)

    api = "/api/v1"
    # SaaS routes with static /agents/custom must precede the legacy /agents/{agent_id} route.
    for r in (v1_system.router, v1_ai.router, v1_saas.router, v1_operations.router, v1_agents.router, v1_knowledge.router,
              v1_analytics.router, v1_conversations.router, v1_weather.router):
        app.include_router(r, prefix=api)
    legacy.mount_legacy(
        app, composer_requires_auth=settings.is_production or settings.legacy_composer_requires_auth,
        public_chat_enabled=settings.allow_legacy_public_chat,
    )

    @app.get("/", tags=["Root"], include_in_schema=False)
    def root():
        return {"message": settings.platform_name, "version": __version__, "docs": "/docs", "health": f"{api}/health"}

    return app


def _wire(app: FastAPI, svc: Services) -> None:
    """Build agents + orchestrator for the given services (idempotent)."""
    knowledge, analytics, web, ngo = KnowledgeAgent(svc), AnalyticsAgent(svc), WebResearchAgent(svc), NgoAgent()
    from gateway.weather import WeatherAgent
    agents = {"ngo": ngo, "knowledge": knowledge, "web": web, "analytics": analytics, "weather": WeatherAgent()}

    def parse_fn(text: str) -> dict:
        engine = svc.engine
        if engine is None:
            raise RuntimeError("analytics engine not running")
        return engine.service.parse_only(text, "en")

    app.state.services = svc
    app.state.orchestrator = AgentOrchestrator(svc, agents, IntentClassifier(parse_fn))
