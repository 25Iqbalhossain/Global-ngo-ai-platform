"""
Shared exception hierarchy for all LLM providers.

Every provider (Groq, OpenRouter, OpenAI, Gemini, ...) must translate its own
SDK-specific errors into one of these common exceptions before letting them
propagate. The ProviderRouter only ever inspects these types — it never
imports or catches SDK-specific exceptions directly.
"""

from __future__ import annotations


class LLMProviderError(Exception):
    """Base class for all normalized provider errors."""

    def __init__(
        self,
        message: str,
        provider: str | None = None,
        original_exception: Exception | None = None,
    ):
        super().__init__(message)
        self.provider = provider
        self.original_exception = original_exception


class RateLimitError(LLMProviderError):
    """Provider returned HTTP 429 / a rate-limit signal. Safe to fall back."""


class QuotaExceededError(LLMProviderError):
    """Provider quota / free-tier credits exhausted. Safe to fall back."""


class TemporaryProviderError(LLMProviderError):
    """5xx, timeout, or connection failure. Safe to fall back."""


class AuthenticationError(LLMProviderError):
    """Invalid / missing API key (401/403). Do NOT fall back — this is a config bug."""


class InvalidRequestError(LLMProviderError):
    """Malformed request / unsupported params (400). Do NOT fall back — this is a code bug."""


class AllProvidersExhaustedError(LLMProviderError):
    """Raised by the router when every configured provider has failed or was skipped."""

    def __init__(self, message: str, attempts: list[dict] | None = None):
        super().__init__(message)
        self.attempts = attempts or []


# Exceptions that justify moving to the next provider in priority order.
FALLBACK_TRIGGERING_ERRORS = (RateLimitError, QuotaExceededError, TemporaryProviderError)

# Exceptions that must abort the whole request immediately (no fallback).
NON_RECOVERABLE_ERRORS = (AuthenticationError, InvalidRequestError)
