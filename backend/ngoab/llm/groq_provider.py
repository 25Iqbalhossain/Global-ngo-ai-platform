from ngoab.config.settings import settings
from ngoab.llm.openai_compatible_provider import OpenAICompatibleProvider

GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class GroqProvider(OpenAICompatibleProvider):
    """Groq's OpenAI-compatible chat-completions endpoint."""

    provider_label = "groq"

    def __init__(self, model: str | None = None):
        super().__init__(
            api_key=settings.groq_api_key,
            base_url=GROQ_BASE_URL,
            model=model or settings.groq_model_name,
        )

    def _extra_params(self) -> dict:
        # gpt-oss models on Groq accept reasoning_effort (low|medium|high).
        effort = (settings.llm_reasoning_effort or "").strip().lower()
        if effort and "gpt-oss" in (self.model or "").lower():
            return {"reasoning_effort": effort}
        return {}
