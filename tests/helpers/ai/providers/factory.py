import importlib

from tests.helpers.ai.config import SPECS
from tests.helpers.ai.providers.base import ProviderError

REGISTRY = {
    "anthropic": "tests.helpers.ai.providers.anthropic_provider:AnthropicProvider",
    "openai": "tests.helpers.ai.providers.openai_provider:OpenAIProvider",
}


def create_provider(settings):
    target = REGISTRY.get(settings.provider)
    if not target:
        raise ProviderError(f"Unknown AI provider '{settings.provider}'")
    module_name, _, class_name = target.partition(":")
    try:
        provider_class = getattr(importlib.import_module(module_name), class_name)
        return provider_class(settings)
    except ImportError as error:
        package = SPECS[settings.provider].package
        raise ProviderError(f"The {settings.provider} SDK is not installed. Run: pip install {package}") from error