"""Service container: owns the lifecycle of every subsystem engine.

Design goals
  * One process, no extra microservices: the Knowledge engine (ChatbotController) and the Analytics engine
    (composer Engine) are plain in-process objects.
  * Isolation: if OpenSearch/Redis is down the Analytics agent keeps working, and vice versa. A failed
    start-up is recorded, reported by /health, and retried lazily (rate-limited) on the next request.
  * Testability: engines can be injected, so tests need no OpenSearch, Redis or LLM.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from gateway.config import PlatformSettings
from gateway.errors import SubsystemUnavailable
from gateway.platform_db import PlatformDB
from ngoab.utils.logger import logger


class Services:
    def __init__(self, settings: PlatformSettings, platform_db: PlatformDB, *,
                 controller: Any = None, engine: Any = None, composer_settings: Any = None, llm: Any = None):
        self.settings = settings
        self.db = platform_db
        self.controller = controller
        self.engine = engine
        self.composer_settings = composer_settings
        self._llm = llm
        self._injected_controller = controller is not None
        self._injected_engine = engine is not None
        self.knowledge_error: str | None = None
        self.analytics_error: str | None = None
        self._attempt: dict[str, float] = {}
        self._locks = {"knowledge": asyncio.Lock(), "analytics": asyncio.Lock()}
        self.web_search = None            # set by app.py (adapters.web_search.build_provider)

    # ------------------------------------------------------------------ knowledge
    def _build_controller(self):
        from ngoab.api.chatbot_controller import ChatbotController   # heavy imports: lazily
        return ChatbotController()

    async def _start_knowledge(self) -> None:
        controller = await asyncio.to_thread(self._build_controller)
        await controller.setup_async()
        self.controller = controller
        self.knowledge_error = None
        logger.info(f"[Gateway] Knowledge engine ready ({controller.total_vectors} vectors).")

    async def get_controller(self):
        if self.controller is not None:
            return self.controller
        if not self.settings.knowledge_enabled:
            raise SubsystemUnavailable("knowledge", "disabled by configuration (KNOWLEDGE_ENABLED=false)")
        async with self._locks["knowledge"]:
            if self.controller is None:
                self._throttle("knowledge")
                try:
                    await self._start_knowledge()
                except Exception as exc:
                    self.knowledge_error = f"{type(exc).__name__}: {exc}"[:300]
                    logger.error(f"[Gateway] Knowledge engine failed to start: {self.knowledge_error}")
        if self.controller is None:
            raise SubsystemUnavailable("knowledge", self.knowledge_error or "not started")
        return self.controller

    # ------------------------------------------------------------------ analytics
    def _build_engine(self):
        from composer.config import get_settings
        from composer.core.engine import Engine
        from composer.db.database import Database
        cs = self.composer_settings or get_settings()
        self.composer_settings = cs
        return Engine(Database(cs.database_url, cs.query_timeout_ms), cs)

    async def get_engine(self):
        if self.engine is not None:
            return self.engine
        if not self.settings.analytics_enabled:
            raise SubsystemUnavailable("analytics", "disabled by configuration (ANALYTICS_ENABLED=false)")
        async with self._locks["analytics"]:
            if self.engine is None:
                self._throttle("analytics")
                try:
                    self.engine = await asyncio.to_thread(self._build_engine)
                    self.analytics_error = None
                    logger.info("[Gateway] Analytics engine ready.")
                except Exception as exc:
                    self.analytics_error = f"{type(exc).__name__}: {exc}"[:300]
                    logger.error(f"[Gateway] Analytics engine failed to start: {self.analytics_error}")
        if self.engine is None:
            raise SubsystemUnavailable("analytics", self.analytics_error or "not started")
        return self.engine

    def _throttle(self, name: str) -> None:
        """Don't hammer a broken dependency: at most one start attempt per subsystem_retry_seconds."""
        now = time.monotonic()
        last = self._attempt.get(name)
        if last is not None and now - last < self.settings.subsystem_retry_seconds:
            err = getattr(self, f"{name}_error", None)
            raise SubsystemUnavailable(name, (err or "start-up failed") + " (retrying shortly)")
        self._attempt[name] = now

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Best effort eager start so the first user request is fast. Never raises."""
        for name, getter in (("knowledge", self.get_controller), ("analytics", self.get_engine)):
            try:
                await getter()
            except SubsystemUnavailable as exc:
                logger.warning(f"[Gateway] {name} not available at start-up: {exc.message}")

    async def stop(self) -> None:
        if self.controller is not None and not self._injected_controller:
            try:
                await self.controller.shutdown()
            except Exception as exc:
                logger.warning(f"[Gateway] controller shutdown: {exc}")
        if self.engine is not None and not self._injected_engine:
            try:
                self.engine.db.engine.dispose()
            except Exception as exc:
                logger.warning(f"[Gateway] engine dispose: {exc}")

    # ------------------------------------------------------------------ LLM access for the Web agent
    def get_llm(self):
        """The same provider the Knowledge agent uses (PROVIDER_NAME / OPENAI_*). None if not configured."""
        if self._llm is not None:
            return self._llm
        if self.controller is not None and getattr(self.controller, "llm", None) is not None:
            return self.controller.llm
        try:
            from ngoab.config.settings import settings as ngoab_settings
            if not ngoab_settings.openai_api_key and ngoab_settings.provider_name.lower() == "openai":
                return None
            from ngoab.llm.llm_provider import LLMProvider
            self._llm = LLMProvider.get_llm()
            return self._llm
        except Exception as exc:
            logger.warning(f"[Gateway] LLM unavailable for web summaries: {exc}")
            return None
