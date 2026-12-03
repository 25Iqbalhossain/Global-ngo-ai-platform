from ngoab.config.settings import settings
from ngoab.llm.openai_compatible_provider import OpenAICompatibleProvider


class OpenAIProvider(OpenAICompatibleProvider):
    """
    Thin wrapper around the OpenAI chat completions API.

    Now built on top of OpenAICompatibleProvider so it shares request
    handling and error translation with GroqProvider / OpenRouterProvider
    instead of duplicating that logic. Public class name, constructor
    signature (`model: str | None = None`), and behavior are unchanged, so
    every existing caller (LLMProvider.get_llm() legacy 'openai' branch,
    direct imports, tests) keeps working exactly as before.
    """

    provider_label = "openai"

    def __init__(self, model: str | None = None):
        super().__init__(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=model or settings.openai_model_name,
        )
