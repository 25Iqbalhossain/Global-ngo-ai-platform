"""
Shared base class for every provider whose API is OpenAI-compatible
(Groq, OpenRouter, OpenAI itself). Groq and OpenRouter both expose an
OpenAI-compatible `/chat/completions` endpoint, so we reuse the same
`openai.AsyncOpenAI` client with a different `base_url` / `api_key` per
provider instead of duplicating request/response handling three times.

Gemini is NOT OpenAI-compatible and has its own provider (gemini_provider.py).
"""

from __future__ import annotations

import asyncio
from typing import List

import openai
from openai import AsyncOpenAI

from ngoab.config.settings import settings
from ngoab.llm.exceptions import (
    AuthenticationError,
    InvalidRequestError,
    LLMProviderError,
    QuotaExceededError,
    RateLimitError,
    TemporaryProviderError,
)
from ngoab.llm.llm_provider import LLMProvider
from ngoab.utils.logger import logger


class OpenAICompatibleProvider(LLMProvider):
    """
    Base provider for any vendor speaking the OpenAI chat-completions wire format.

    Subclasses only need to set `provider_label`, `base_url`, and pick the
    right API key / default model from settings.
    """

    provider_label: str = "openai-compatible"

    def __init__(self, api_key: str, base_url: str, model: str, extra_query: dict | None = None):
        if not api_key:
            raise AuthenticationError(
                f"No API key configured for provider '{self.provider_label}'.",
                provider=self.provider_label,
            )

        self.model = model
        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=settings.llm_request_timeout_seconds,
            # Retries are handled by the ProviderRouter (fallback), not per-call
            # retries here, so failures surface quickly and the router can act.
            max_retries=0,
            # Some OpenAI-compatible gateways (e.g. LLM AI Router) select the
            # upstream route via a query parameter rather than the `model`
            # field — default_query attaches it to every request.
            default_query=extra_query or None,
        )
        logger.info(
            f"[{self.provider_label}] provider initialized "
            f"model={self.model} base_url={base_url}"
            + (f" extra_query={extra_query}" if extra_query else "")
        )

    def _extra_params(self) -> dict:
        """Provider-specific extra request params (override in subclasses)."""
        return {}

    async def _create(self, **kwargs):
        """chat.completions.create with optional provider extras.

        If the provider rejects the extras (HTTP 400), retry ONCE without them
        so a tuning parameter can never turn into a failed request.
        """
        extra = self._extra_params()
        if extra and not getattr(self, "_extras_rejected", False):
            try:
                return await self.client.chat.completions.create(**kwargs, **extra)
            except openai.BadRequestError as exc:
                self._extras_rejected = True
                logger.warning(
                    f"[{self.provider_label}] extra params {list(extra)} rejected "
                    f"({exc}); disabling them and retrying."
                )
        return await self.client.chat.completions.create(**kwargs)

    async def _create_with_retry(self, **kwargs):
        """chat.completions.create with ONE quick retry on rate-limit / timeout /
        5xx. For streams the retry only covers opening the stream (before any
        text is sent), so the user never sees a restart.
        """
        attempts = 1 + max(0, int(settings.llm_max_retries))
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                return await self._create(**kwargs)
            except (
                openai.RateLimitError,
                openai.APITimeoutError,
                openai.APIConnectionError,
                openai.InternalServerError,
            ) as exc:
                last_exc = exc
                if attempt + 1 >= attempts:
                    break
                delay = 0.6 * (attempt + 1)
                logger.warning(
                    f"[{self.provider_label}] transient error ({type(exc).__name__}); "
                    f"retrying in {delay:.1f}s ({attempt + 1}/{attempts - 1})."
                )
                await asyncio.sleep(delay)
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _length_limit_message() -> str:
        return (
            "\n\n[Response stopped because it reached the configured output limit. "
            "Ask me to continue for the rest.]"
        )

    def _translate_error(self, exc: Exception) -> LLMProviderError:
        """Map an openai-sdk exception to one of our shared exception types."""
        message = str(exc)
        lowered = message.lower()

        if isinstance(exc, openai.AuthenticationError):
            return AuthenticationError(message, provider=self.provider_label, original_exception=exc)

        if isinstance(exc, openai.BadRequestError):
            return InvalidRequestError(message, provider=self.provider_label, original_exception=exc)

        if isinstance(exc, openai.RateLimitError):
            if "insufficient_quota" in lowered or "quota" in lowered or "credit" in lowered:
                return QuotaExceededError(message, provider=self.provider_label, original_exception=exc)
            return RateLimitError(message, provider=self.provider_label, original_exception=exc)

        if isinstance(exc, (openai.APITimeoutError, openai.APIConnectionError)):
            return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)

        if isinstance(exc, openai.InternalServerError):
            return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)

        if isinstance(exc, openai.APIStatusError):
            status_code = getattr(exc, "status_code", None)
            if status_code == 429:
                return RateLimitError(message, provider=self.provider_label, original_exception=exc)
            if status_code in (401, 403):
                return AuthenticationError(message, provider=self.provider_label, original_exception=exc)
            if status_code == 400:
                return InvalidRequestError(message, provider=self.provider_label, original_exception=exc)
            if status_code and status_code >= 500:
                return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)

        # Fallback heuristics for wrapped / non-SDK errors (e.g. urllib timeouts).
        if "timeout" in lowered or "timed out" in lowered or "connection" in lowered:
            return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)
        if "rate limit" in lowered or "rate_limit" in lowered or "429" in lowered:
            return RateLimitError(message, provider=self.provider_label, original_exception=exc)
        if "quota" in lowered or "insufficient_quota" in lowered or "credit" in lowered:
            return QuotaExceededError(message, provider=self.provider_label, original_exception=exc)
        if "invalid api key" in lowered or "unauthorized" in lowered or "401" in lowered:
            return AuthenticationError(message, provider=self.provider_label, original_exception=exc)

        # Unknown failure shape: treat as temporary so the router can still try
        # the next provider rather than hard-failing the whole request.
        return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)

    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        _ = session_id
        try:
            response = await self._create_with_retry(
                model=self.model,
                messages=messages,  # type: ignore
                temperature=temperature,
                max_tokens=max_tokens,
            )

            content = response.choices[0].message.content
            if content is None:
                logger.warning(f"[{self.provider_label}] returned None content")
                return ""

            reply = content.strip()
            finish_reason = response.choices[0].finish_reason
            if finish_reason == "length":
                logger.warning(
                    f"[{self.provider_label}] response reached max_tokens limit "
                    f"model={self.model} max_tokens={max_tokens}"
                )
                reply = f"{reply}{self._length_limit_message()}"

            return reply
        except Exception as exc:
            translated = self._translate_error(exc)
            logger.warning(f"[{self.provider_label}] chat() failed: {translated}")
            raise translated from exc

    async def chat_stream(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ):
        _ = session_id
        try:
            stream = await self._create_with_retry(
                model=self.model,
                messages=messages,  # type: ignore
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                content = choice.delta.content
                if content is not None:
                    yield content
                if choice.finish_reason == "length":
                    yield self._length_limit_message()
        except Exception as exc:
            translated = self._translate_error(exc)
            logger.warning(f"[{self.provider_label}] chat_stream() failed: {translated}")
            raise translated from exc

    async def simple_chat(self, system_prompt: str, user_message: str, **kwargs) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        return await self.chat(messages, **kwargs)