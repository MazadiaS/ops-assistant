from functools import lru_cache

from app.core.config import get_settings
from app.core.errors import ServiceUnavailable
from app.core.language import say
from app.services.llm.base import Provider


@lru_cache
def find_provider() -> Provider | None:
    """The language model from the settings, or None when there is none to use."""
    settings = get_settings()
    choice = settings.llm_provider
    if choice == "auto":
        if settings.anthropic_api_key:
            choice = "anthropic"
        elif settings.openai_api_key or settings.openai_base_url:
            choice = "openai"
        elif settings.is_production:
            # Nobody at work may mistake scripted answers for real ones.
            return None
        else:
            choice = "demo"

    if choice == "anthropic" and settings.anthropic_api_key:
        from app.services.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(settings)
    if choice == "openai" and (settings.openai_api_key or settings.openai_base_url):
        from app.services.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(settings)
    if choice == "demo":
        from app.services.llm.demo_provider import DemoProvider

        return DemoProvider()
    return None


def get_provider() -> Provider:
    provider = find_provider()
    if provider is None:
        raise ServiceUnavailable(
            say("The assistant is not set up yet. An administrator needs to add an API key."),
            code="ai_not_configured",
        )
    return provider


def choose_model(provider: Provider, wanted: str | None) -> str:
    """The model from the assistant's configuration, unless it belongs to a provider that is no longer connected."""
    return wanted if wanted and provider.offers(wanted) else provider.default_model
