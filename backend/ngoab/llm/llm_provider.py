from abc import ABC, abstractmethod
from typing import Any, List, Protocol

from ngoab.config.settings import settings


class ProviderCtor(Protocol):
    def __call__(self, model: str | None = None) -> "LLMProvider":
        ...


class LLMProvider(ABC):
    """Abstract base for all LLM providers used by the app."""

    providers: dict[str, ProviderCtor] = {}

    @abstractmethod
    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        """Send a chat request and return text output."""

    # @abstractmethod
    # async def chat_stream(
    #     self,
    #     messages: List[dict],
    #     temperature: float = 0.2,
    #     max_tokens: int = 1500,
    #     session_id: str | None = None,
    # ):
    #     """Send a chat request and return an async generator for streaming."""

    @abstractmethod
    async def simple_chat(self, system_prompt: str, user_message: str, **kwargs) -> str:
        """Convenience helper for system+user chat."""

    @staticmethod
    def get_summarizer() -> Any:
        """Create a chat model instance for summarization middleware."""
        from langchain.chat_models import init_chat_model

        summarizer = init_chat_model(
            settings.summarizer_model_name,
            configurable_fields=(
                "temperature",
                "max_tokens",
                "api_key",
                "timeout",
                "request_timeout",
                "max_retries",
            ),
        )

        configurable: dict[str, object] = {
            "timeout": settings.llm_request_timeout_seconds,
            "request_timeout": settings.llm_request_timeout_seconds,
            "max_retries": settings.llm_max_retries,
        }
        if settings.summarizer_api_key:
            configurable["api_key"] = settings.summarizer_api_key
        if configurable:
            summarizer = summarizer.with_config(configurable=configurable)

        return summarizer

    @staticmethod
    def get_llm(model: str | None = None) -> "LLMProvider":
        """Return the configured chat LLM.

        PROVIDER_NAME=openai (default) -> OpenAI directly, model OPENAI_MODEL_NAME
                                          (gpt-4o-mini). One network hop, fastest.
        PROVIDER_NAME=router           -> optional fallback chain (PROVIDER_PRIORITY).
        PROVIDER_NAME=langchain        -> legacy LangChain wrapper (CHAT_MODEL_NAME).
        """
        provider_name = settings.provider_name.strip().lower()

        if provider_name == "openai":
            from ngoab.llm.openai_provider import OpenAIProvider

            return OpenAIProvider(model=model or settings.openai_model_name)

        if provider_name == "router":
            from ngoab.llm.provider_router import ProviderRouter

            return ProviderRouter()

        if provider_name == "langchain":
            from ngoab.llm.langchain_provider import LangchainProvider

            return LangchainProvider(model=model or settings.chat_model_name)

        raise ValueError(
            f"Unsupported PROVIDER_NAME '{provider_name}'. Supported: openai, router, langchain"
        )
