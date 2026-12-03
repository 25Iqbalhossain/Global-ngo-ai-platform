from __future__ import annotations

from typing import List

from ngoab.config.settings import settings
from ngoab.llm.exceptions import (
    FALLBACK_TRIGGERING_ERRORS,
    LLMProviderError,
    NON_RECOVERABLE_ERRORS,
)
from ngoab.llm.openai_compatible_provider import OpenAICompatibleProvider
from ngoab.utils.logger import logger


class LLMAIRouterProvider(OpenAICompatibleProvider):
    """
    LLM AI Router (https://llmairouter.com) — a self-service router that sits
    in front of 50+ LLM providers (OpenAI, Anthropic, Gemini, etc.) behind a
    single OpenAI-compatible `/chat/completions` endpoint. You add your
    upstream provider credentials once in the LLM AI Router dashboard
    (https://llmairouter.com/dashboard), then authenticate to the router
    itself with a single router API key here.

    LLM AI Router selects which Route (and its backing Stack) handles the
    request via a `route` query parameter, e.g.:
        /api/v1/chat/completions?route=ngogov
    The `model` field in the request body selects which model within that
    Stack's ordered "Models" list (Dashboard → Stacks → Edit Stack) to try.

    Whether the platform itself cascades through the rest of that list on
    failure is not something we've confirmed — so this provider does its
    OWN client-side fallback across LLMAIROUTER_MODELS (a comma-separated
    list), trying each model in order and moving to the next one on a
    recoverable error. This makes model-level fallback deterministic
    regardless of platform-side behavior.
    """

    provider_label = "llmairouter"

    def __init__(self, model: str | None = None):
        self._models: List[str] = (
            [model] if model else list(settings.llmairouter_models)
        )
        if not self._models:
            raise ValueError(
                "LLMAIROUTER_MODELS is not set. Set it to a comma-separated "
                "list of model IDs from your Stack's ordered 'Models' list "
                "(Dashboard → Stacks → Edit Stack), in the order you want "
                "them tried, e.g. "
                "LLMAIROUTER_MODELS=ms/mistral-large-latest,gr/llama-3.3-70b-versatile"
            )

        # Initialize the shared client using the first model; self.model is
        # swapped per-attempt inside chat().
        super().__init__(
            api_key=settings.llmairouter_api_key,
            base_url=settings.llmairouter_base_url,
            model=self._models[0],
            extra_query={"route": settings.llmairouter_route},
        )

    async def chat(
        self,
        messages: List[dict],
        temperature: float = 0.2,
        max_tokens: int = 1500,
        session_id: str | None = None,
    ) -> str:
        last_exc: Exception | None = None

        for model_id in self._models:
            self.model = model_id
            try:
                return await super().chat(
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    session_id=session_id,
                )
            except NON_RECOVERABLE_ERRORS:
                # Bad key / bad request is a config issue, not model-specific —
                # never fall through to the next model.
                raise
            except FALLBACK_TRIGGERING_ERRORS as exc:
                last_exc = exc
                logger.warning(
                    f"[llmairouter] model={model_id} failed ({type(exc).__name__}) "
                    "— trying next model in LLMAIROUTER_MODELS..."
                )
                continue
            except LLMProviderError as exc:
                last_exc = exc
                logger.warning(
                    f"[llmairouter] model={model_id} failed (unclassified: {exc}) "
                    "— trying next model in LLMAIROUTER_MODELS..."
                )
                continue

        # All models in the list failed — re-raise the last error so the
        # ProviderRouter can decide whether to fall back to the next provider.
        raise last_exc