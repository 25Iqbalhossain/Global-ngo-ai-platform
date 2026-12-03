"""
Gemini provider. Google's API is not OpenAI-compatible, so this reuses the
`langchain_google_genai.ChatGoogleGenerativeAI` wrapper that the project
already depends on (see langchain_provider.py) instead of adding a new SDK.
"""

from __future__ import annotations

from typing import List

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


class GeminiProvider(LLMProvider):
    provider_label = "gemini"

    def __init__(self, model: str | None = None):
        if not settings.google_api_key:
            raise AuthenticationError(
                "No API key configured for provider 'gemini'.",
                provider=self.provider_label,
            )

        from langchain_google_genai import ChatGoogleGenerativeAI

        self.model = model or settings.gemini_model_name
        self._chat_model = ChatGoogleGenerativeAI(
            model=self.model,
            google_api_key=settings.google_api_key,
            timeout=settings.llm_request_timeout_seconds,
            max_retries=0,
        )
        logger.info(f"[gemini] provider initialized model={self.model}")

    def _translate_error(self, exc: Exception) -> LLMProviderError:
        try:
            from google.api_core import exceptions as g_exc
        except ImportError:
            g_exc = None  # type: ignore

        message = str(exc)
        lowered = message.lower()

        if g_exc is not None:
            if isinstance(exc, g_exc.ResourceExhausted):
                return QuotaExceededError(message, provider=self.provider_label, original_exception=exc)
            if isinstance(exc, g_exc.TooManyRequests):
                return RateLimitError(message, provider=self.provider_label, original_exception=exc)
            if isinstance(exc, (g_exc.ServiceUnavailable, g_exc.DeadlineExceeded, g_exc.InternalServerError)):
                return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)
            if isinstance(exc, (g_exc.PermissionDenied, g_exc.Unauthenticated)):
                return AuthenticationError(message, provider=self.provider_label, original_exception=exc)
            if isinstance(exc, g_exc.InvalidArgument):
                return InvalidRequestError(message, provider=self.provider_label, original_exception=exc)

        if "429" in lowered or "rate limit" in lowered:
            return RateLimitError(message, provider=self.provider_label, original_exception=exc)
        if "quota" in lowered or "resource_exhausted" in lowered:
            return QuotaExceededError(message, provider=self.provider_label, original_exception=exc)
        if "timeout" in lowered or "unavailable" in lowered or "deadline" in lowered:
            return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)
        if "api key" in lowered or "permission" in lowered or "unauthenticated" in lowered:
            return AuthenticationError(message, provider=self.provider_label, original_exception=exc)
        if "invalid" in lowered:
            return InvalidRequestError(message, provider=self.provider_label, original_exception=exc)

        return TemporaryProviderError(message, provider=self.provider_label, original_exception=exc)

    @staticmethod
    def _to_langchain_messages(messages: List[dict]):
        from langchain.messages import AIMessage, HumanMessage, SystemMessage

        converted = []
        for message in messages:
            role = str(message.get("role", "user")).lower()
            content = message.get("content", "")
            if not isinstance(content, str):
                content = str(content)
            if role == "system":
                converted.append(SystemMessage(content=content))
            elif role in {"assistant", "ai"}:
                converted.append(AIMessage(content=content))
            else:
                converted.append(HumanMessage(content=content))
        return converted

    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        _ = session_id
        try:
            langchain_messages = self._to_langchain_messages(messages)
            runnable = self._chat_model.bind(temperature=temperature, max_output_tokens=max_tokens)
            result = await runnable.ainvoke(langchain_messages)
            content = getattr(result, "content", "")
            return content.strip() if isinstance(content, str) else str(content).strip()
        except Exception as exc:
            translated = self._translate_error(exc)
            logger.warning(f"[gemini] chat() failed: {translated}")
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
            langchain_messages = self._to_langchain_messages(messages)
            runnable = self._chat_model.bind(temperature=temperature, max_output_tokens=max_tokens)
            async for chunk in runnable.astream(langchain_messages):
                content = getattr(chunk, "content", None)
                if content is not None:
                    yield str(content)
        except Exception as exc:
            translated = self._translate_error(exc)
            logger.warning(f"[gemini] chat_stream() failed: {translated}")
            raise translated from exc

    async def simple_chat(self, system_prompt: str, user_message: str, **kwargs) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        return await self.chat(messages, **kwargs)