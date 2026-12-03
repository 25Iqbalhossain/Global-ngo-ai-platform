"""LLM layer.

Only the lightweight pieces are imported eagerly. Optional providers
(Groq / OpenRouter / Gemini / LangChain / LLM AI Router) are loaded lazily by
``ProviderRouter`` when - and only when - they are listed in PROVIDER_PRIORITY,
so a missing optional SDK can never break start-up and start-up stays fast.

The shipped configuration uses OpenAI (gpt-4o-mini) only.
"""
from ngoab.llm.exceptions import (
    AllProvidersExhaustedError,
    AuthenticationError,
    InvalidRequestError,
    LLMProviderError,
    QuotaExceededError,
    RateLimitError,
    TemporaryProviderError,
)
from ngoab.llm.llm_provider import LLMProvider
from ngoab.llm.openai_provider import OpenAIProvider
from ngoab.llm.provider_router import ProviderRouter

__all__ = [
    "LLMProvider",
    "OpenAIProvider",
    "ProviderRouter",
    "LLMProviderError",
    "RateLimitError",
    "QuotaExceededError",
    "TemporaryProviderError",
    "AuthenticationError",
    "InvalidRequestError",
    "AllProvidersExhaustedError",
]
