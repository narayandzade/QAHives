import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv(override=True)
except ImportError:
    pass


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    key_env: str
    default_model: str
    package: str


SPECS = {
    "anthropic": ProviderSpec("anthropic", "ANTHROPIC_API_KEY", "claude-sonnet-5-5", "anthropic"),
    "openai": ProviderSpec("openai", "OPENAI_API_KEY", "gpt-4o", "openai"),
}


def flag(name, default):
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def number(name, default):
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def text(name):
    return (os.getenv(name) or "").strip()


def resolve_provider(requested):
    if requested in SPECS:
        return requested
    for name, spec in SPECS.items():
        if text(spec.key_env):
            return name
    return ""


@dataclass(frozen=True)
class AiSettings:
    enabled: bool
    provider: str
    api_key: str
    model: str
    max_steps: int
    max_tokens: int
    max_controls: int
    text_limit: int
    call_budget: int
    retries: int

    @property
    def ready(self):
        return self.enabled and bool(self.provider) and bool(self.api_key)


def load_settings():
    provider = resolve_provider((text("QA_AI_PROVIDER") or "auto").lower())
    spec = SPECS.get(provider)
    return AiSettings(
        enabled=flag("QA_AI_ENABLED", True),
        provider=provider,
        api_key=text(spec.key_env) if spec else "",
        model=(text(f"QA_AI_MODEL_{provider.upper()}") or text("QA_AI_MODEL") or spec.default_model) if spec else "",
        max_steps=number("QA_AI_MAX_STEPS", 14),
        max_tokens=number("QA_AI_MAX_TOKENS", 500),
        max_controls=number("QA_AI_MAX_CONTROLS", 120),
        text_limit=number("QA_AI_TEXT_LIMIT", 1500),
        call_budget=number("QA_AI_CALL_BUDGET", 150),
        retries=number("QA_AI_RETRIES", 3),
    )
