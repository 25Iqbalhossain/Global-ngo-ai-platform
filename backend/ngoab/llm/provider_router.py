"""
ProviderRouter — the single component responsible for selecting which LLM
provider handles a given request, and for automatically falling back to the
next configured provider when the current one is rate-limited, out of quota,
or temporarily unavailable.

Design notes:
  * The router itself implements the LLMProvider interface, so it is a
    drop-in replacement for whatever `LLMProvider.get_llm()` used to return.
    No agent, controller, or route needs to change.
  * Individual providers only talk to their own API and only raise the
    shared exception types in app/llm/exceptions.py. The router never
    imports an SDK-specific exception.
  * Provider instances are created once (lazily, on first use) and reused
    for the lifetime of the process — no per-request client construction.
  * Providers with no API key configured are skipped automatically and only
    logged once (at first access), not on every request.
"""

from __future__ import annotations

import time
import uuid
from typing import List

from ngoab.config.settings import settings
from ngoab.llm.exceptions import (
    AllProvidersExhaustedError,
    AuthenticationError,
    FALLBACK_TRIGGERING_ERRORS,
    LLMProviderError,
    NON_RECOVERABLE_ERRORS,
)
from ngoab.llm.llm_provider import LLMProvider
from ngoab.utils.logger import logger

# Registry of provider name -> constructor. Keys must match the values used
# in PROVIDER_PRIORITY (backend/.env). Adding a 5th provider later only means
# adding one line here plus one line in settings.py — the router itself does
# not need to change.
_PROVIDER_CONSTRUCTORS = {}


def _load_constructors():
    """Lazy import so importing provider_router.py never fails just because
    one optional SDK (e.g. langchain-google-genai) isn't installed yet."""
    if _PROVIDER_CONSTRUCTORS:
        return _PROVIDER_CONSTRUCTORS

    from ngoab.llm.groq_provider import GroqProvider
    from ngoab.llm.openrouter_provider import OpenRouterProvider
    from ngoab.llm.openai_provider import OpenAIProvider
    from ngoab.llm.gemini_provider import GeminiProvider
    from ngoab.llm.llmairouter_provider import LLMAIRouterProvider

    _PROVIDER_CONSTRUCTORS.update(
        {
            "groq": GroqProvider,
            "openrouter": OpenRouterProvider,
            "openai": OpenAIProvider,
            "gemini": GeminiProvider,
            "llmairouter": LLMAIRouterProvider,
        }
    )
    return _PROVIDER_CONSTRUCTORS


class ProviderRouter(LLMProvider):
    """Tries providers in `settings.provider_priority` order until one succeeds."""

    def __init__(self):
        self._priority: List[str] = list(settings.provider_priority)
        self._instances: dict[str, LLMProvider] = {}
        self._unavailable: set[str] = set()  # providers with no key / bad init, skip silently after first log

        if not self._priority:
            raise ValueError(
                "PROVIDER_PRIORITY is empty. Configure at least one provider, "
                "e.g. PROVIDER_PRIORITY=groq,openrouter,openai,gemini"
            )

        logger.info(f"[ProviderRouter] priority order: {self._priority}")

    def _get_provider(self, name: str) -> LLMProvider | None:
        """Return a cached provider instance, constructing it on first use.
        Returns None (and remembers it) if the provider has no key / fails init."""
        if name in self._instances:
            return self._instances[name]
        if name in self._unavailable:
            return None

        constructors = _load_constructors()
        ctor = constructors.get(name)
        if ctor is None:
            logger.warning(f"[ProviderRouter] Unknown provider '{name}' in PROVIDER_PRIORITY — skipping.")
            self._unavailable.add(name)
            return None

        try:
            instance = ctor()
        except AuthenticationError:
            logger.info(f"[ProviderRouter] Skipping '{name}': no API key configured.")
            self._unavailable.add(name)
            return None
        except Exception as exc:
            logger.warning(f"[ProviderRouter] Skipping '{name}': failed to initialize ({exc}).")
            self._unavailable.add(name)
            return None

        self._instances[name] = instance
        return instance

    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        request_id = uuid.uuid4().hex[:8]
        request_started = time.perf_counter()
        attempts: list[dict] = []

        logger.info(
            f"[ProviderRouter][{request_id}] new request session_id={session_id or '-'} "
            f"candidates={self._priority}"
        )

        for provider_name in self._priority:
            provider = self._get_provider(provider_name)
            if provider is None:
                attempts.append({"provider": provider_name, "outcome": "skipped_no_key"})
                continue

            attempt_started = time.perf_counter()
            try:
                reply = await provider.chat(
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    session_id=session_id,
                )
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                total_ms = (time.perf_counter() - request_started) * 1000
                attempts.append(
                    {"provider": provider_name, "outcome": "success", "elapsed_ms": round(elapsed_ms, 1)}
                )
                logger.info(
                    f"[ProviderRouter][{request_id}] SUCCESS provider={provider_name} "
                    f"model={getattr(provider, 'model', '?')} elapsed={elapsed_ms:.0f}ms "
                    f"attempts={len(attempts)} total={total_ms:.0f}ms"
                )
                return reply

            except NON_RECOVERABLE_ERRORS as exc:
                # Invalid key / invalid request are config or code bugs — never fall back.
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                logger.error(
                    f"[ProviderRouter][{request_id}] NON-RECOVERABLE error on provider={provider_name} "
                    f"elapsed={elapsed_ms:.0f}ms error={exc}"
                )
                raise

            except FALLBACK_TRIGGERING_ERRORS as exc:
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                attempts.append(
                    {
                        "provider": provider_name,
                        "outcome": type(exc).__name__,
                        "elapsed_ms": round(elapsed_ms, 1),
                    }
                )
                logger.warning(
                    f"[ProviderRouter][{request_id}] FAILED provider={provider_name} "
                    f"reason={type(exc).__name__} elapsed={elapsed_ms:.0f}ms — trying next provider..."
                )
                continue

            except LLMProviderError as exc:
                # Any other normalized error we didn't explicitly classify:
                # be conservative and try the next provider rather than failing outright.
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                attempts.append(
                    {
                        "provider": provider_name,
                        "outcome": type(exc).__name__,
                        "elapsed_ms": round(elapsed_ms, 1),
                    }
                )
                logger.warning(
                    f"[ProviderRouter][{request_id}] FAILED (unclassified) provider={provider_name} "
                    f"error={exc} — trying next provider..."
                )
                continue

        total_ms = (time.perf_counter() - request_started) * 1000
        logger.error(
            f"[ProviderRouter][{request_id}] ALL PROVIDERS EXHAUSTED after {total_ms:.0f}ms "
            f"attempts={attempts}"
        )
        raise AllProvidersExhaustedError(
            "All configured LLM providers failed or are unavailable. Please try again shortly.",
            attempts=attempts,
        )

    async def chat_stream(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ):
        """
        Streams from the first working provider in priority order.

        If a provider fails BEFORE sending its first chunk, the user has seen
        nothing yet, so we silently move on to the next provider (same safety
        net chat() has). Once text has started flowing we cannot switch
        without a visible restart, so a mid-stream failure is re-raised.
        """
        last_error: Exception | None = None
        for provider_name in self._priority:
            provider = self._get_provider(provider_name)
            if provider is None:
                continue
            logger.info(f"[ProviderRouter] chat_stream() delegating to provider={provider_name}")
            started = False
            try:
                async for chunk in provider.chat_stream(
                    messages, temperature=temperature, max_tokens=max_tokens, session_id=session_id
                ):
                    started = True
                    yield chunk
                return
            except Exception as exc:
                if started:
                    raise
                last_error = exc
                logger.warning(
                    f"[ProviderRouter] chat_stream() provider={provider_name} failed before "
                    f"first chunk ({exc}); trying next provider."
                )
                continue

        raise AllProvidersExhaustedError(
            "All configured LLM providers failed or are unavailable. Please try again shortly."
        ) from last_error

    async def simple_chat(self, system_prompt: str, user_message: str, **kwargs) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        return await self.chat(messages, **kwargs)