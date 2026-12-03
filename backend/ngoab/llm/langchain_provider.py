import asyncio
import random
import re
from time import perf_counter
from typing import Any, List

from langchain.messages import AIMessage, HumanMessage, SystemMessage

from ngoab.config.settings import settings
from ngoab.llm.llm_provider import LLMProvider
from ngoab.utils.logger import logger
from ngoab.utils.token_counter import estimate_messages_tokens, estimate_text_tokens


class LangchainProvider(LLMProvider):
    """LangChain-backed provider without implicit thread replay."""

    RATE_LIMIT_RETRY_PATTERN = re.compile(r"try again in ([0-9.]+)s", re.IGNORECASE)

    def __init__(self, model: str | None = None):
        self.model = model or settings.chat_model_name
        self._chat_model = self._build_chat_model(self.model)
        logger.info(f"LangchainProvider initialized with model: {self.model}")

    def _build_chat_model(self, model_name: str):
        if ":" not in model_name:
            raise ValueError(
                "CHAT_MODEL_NAME must be in the format '<provider>:<model>', "
                "for example 'groq:llama-3.1-8b-instant'"
            )

        provider, actual_model = model_name.split(":", 1)
        provider = provider.strip().lower()
        actual_model = actual_model.strip()

        if not settings.chat_api_key:
            raise ValueError("CHAT_API_KEY is required but was not provided.")

        if provider == "groq":
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=actual_model,
                api_key=settings.chat_api_key,
                max_retries=settings.llm_max_retries,
                timeout=settings.llm_request_timeout_seconds,
            )

        if provider == "openai":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=actual_model,
                api_key=settings.chat_api_key,
                max_retries=settings.llm_max_retries,
                timeout=settings.llm_request_timeout_seconds,
            )

        if provider in {"google", "gemini"}:
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=actual_model,
                google_api_key=settings.chat_api_key,
            )

        raise ValueError(
            f"Unsupported chat provider '{provider}'. "
            "Supported providers: groq, openai, google, gemini"
        )

    def configure_agent(self, **_: Any) -> None:
        logger.info("[LangchainProvider] configure_agent() is a no-op in bounded-memory mode.")

    @staticmethod
    def _to_langchain_messages(messages: List[dict]) -> List[Any]:
        converted: List[Any] = []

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

    @staticmethod
    def _status_code(exc: Exception) -> int | None:
        status_code = getattr(exc, "status_code", None)
        if isinstance(status_code, int):
            return status_code

        response = getattr(exc, "response", None)
        if response is not None:
            code = getattr(response, "status_code", None)
            if isinstance(code, int):
                return code
        return None

    @classmethod
    def _is_rate_limit_error(cls, exc: Exception) -> bool:
        status_code = cls._status_code(exc)
        if status_code == 429:
            return True
        lowered = str(exc).lower()
        return "rate_limit_exceeded" in lowered or "rate limit" in lowered

    @classmethod
    def _retry_delay_seconds(cls, exc: Exception, attempt: int) -> float:
        match = cls.RATE_LIMIT_RETRY_PATTERN.search(str(exc))
        if match:
            try:
                hinted = float(match.group(1))
                return min(
                    settings.rate_limit_retry_max_seconds,
                    max(0.2, hinted + random.uniform(0.05, 0.35)),
                )
            except ValueError:
                pass

        base_delay = settings.rate_limit_retry_base_seconds * (2 ** max(0, attempt - 1))
        jitter = random.uniform(0.05, 0.35)
        return min(settings.rate_limit_retry_max_seconds, base_delay + jitter)

    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        started_at = perf_counter()
        input_tokens = estimate_messages_tokens(messages)
        langchain_messages = self._to_langchain_messages(messages)
        runnable = self._chat_model.bind(
            temperature=temperature,
            max_tokens=max_tokens,
        )
        max_attempts = max(1, settings.rate_limit_retry_attempts + 1)

        for attempt in range(1, max_attempts + 1):
            try:
                invoke_started = perf_counter()
                result = await runnable.ainvoke(langchain_messages)
                invoke_seconds = perf_counter() - invoke_started

                text_value = getattr(result, "text", None)
                if isinstance(text_value, str):
                    reply = text_value.strip()
                else:
                    content = getattr(result, "content", "")
                    reply = content.strip() if isinstance(content, str) else str(content).strip()

                output_tokens = estimate_text_tokens(reply)
                total_seconds = perf_counter() - started_at
                logger.info(
                    "[LangchainProvider] tokens "
                    f"session_id={session_id or '-'} attempt={attempt}/{max_attempts} "
                    f"input_tokens~={input_tokens} output_tokens~={output_tokens} "
                    f"max_output_tokens={max_tokens} invoke={invoke_seconds:.2f}s total={total_seconds:.2f}s"
                )
                logger.debug(f"LLM reply ({len(reply)} chars): {reply[:120]}...")
                return reply

            except Exception as exc:
                total_seconds = perf_counter() - started_at
                if self._is_rate_limit_error(exc) and attempt < max_attempts:
                    delay = self._retry_delay_seconds(exc, attempt)
                    logger.warning(
                        "[LangchainProvider] upstream 429 "
                        f"session_id={session_id or '-'} attempt={attempt}/{max_attempts} "
                        f"retry_in={delay:.2f}s error={exc}"
                    )
                    await asyncio.sleep(delay)
                    continue

                logger.error(
                    f"LangChain provider error after {total_seconds:.2f}s: {exc}"
                )
                raise

        raise RuntimeError("LangchainProvider exhausted retries without returning a response.")

    # async def chat_stream(
    #     self,
    #     messages: List[dict],
    #     temperature: float = 0.2,
    #     max_tokens: int = 1500,
    #     session_id: str | None = None,
    # ):
    #     """Send a chat request and return an async generator for streaming."""
    #     _ = session_id
    #     langchain_messages = self._to_langchain_messages(messages)
    #     runnable = self._chat_model.bind(
    #         temperature=temperature,
    #         max_tokens=max_tokens,
    #     )
    #     try:
    #         async for chunk in runnable.astream(langchain_messages):
    #             content = getattr(chunk, "content", None)
    #             if content is not None:
    #                 yield str(content)
    #     except Exception as exc:
    #         logger.error(f"LangChain streaming error: {exc}")
    #         raise

    async def simple_chat(self, system_prompt: str, user_message: str, **kwargs) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        return await self.chat(messages, **kwargs)
