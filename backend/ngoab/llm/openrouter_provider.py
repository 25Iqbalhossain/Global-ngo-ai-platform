from ngoab.config.settings import settings
from ngoab.llm.openai_compatible_provider import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter's OpenAI-compatible chat-completions endpoint."""

    provider_label = "openrouter"

    def __init__(self, model: str | None = None):
        super().__init__(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            model=model or settings.openrouter_model_name,
        )

    def _extra_params(self) -> dict:
        effort = (settings.llm_reasoning_effort or "").strip().lower()
        if effort and "gpt-oss" in (self.model or "").lower():
            return {"extra_body": {"reasoning": {"effort": effort}}}
        return {}
