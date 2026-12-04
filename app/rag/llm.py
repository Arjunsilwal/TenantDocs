"""LLM client: the platform's Claude by default, or a company's own provider and API key.

Tests replace `generate` with a fake. Providers:
  anthropic  Anthropic SDK
  openai     OpenAI SDK
  gemini     OpenAI SDK pointed at Google's OpenAI-compatible endpoint
"""
from anthropic import Anthropic
from openai import OpenAI

from app.config import settings

# Models offered when a company uses the platform's key (it pays for them), so only these.
AVAILABLE_MODELS: dict[str, str] = {
    "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, lowest cost)",
    "claude-sonnet-5-5": "Claude Sonnet 5.5 (balanced)",
    "claude-opus-5-5": "Claude Opus 5.5 (most capable)",
    "claude-fable-5-2": "Claude Fable 5.2",
}

# Providers a company can use with its OWN key. Model ids here are suggestions: the company
# pays, so it may type any model its key supports (validated for shape only).
PROVIDERS: dict[str, dict] = {
    "anthropic": {
        "label": "Anthropic (Claude)",
        "models": list(AVAILABLE_MODELS),
    },
    "openai": {
        "label": "OpenAI (ChatGPT)",
        "models": ["gpt-4o", "gpt-4o-mini"],
    },
    "gemini": {
        "label": "Google (Gemini)",
        "models": ["gemini-2.0-flash", "gemini-1.5-pro"],
    },
}
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
REQUEST_TIMEOUT = 60


class LLMUnavailable(Exception):
    """No API key configured, or the LLM call failed."""


def generate(
    system: str,
    user: str,
    model: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
) -> str:
    """Answer with the given provider/key/model; None means the platform's Claude default."""
    provider = provider or "anthropic"
    key = api_key or (settings.anthropic_api_key if provider == "anthropic" else "")
    if not key:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set" if provider == "anthropic"
                             else "No API key configured")
    model = model or settings.llm_model
    try:
        if provider == "anthropic":
            return _anthropic(key, model, system, user)
        if provider == "openai":
            return _openai_compatible(OpenAI(api_key=key, timeout=REQUEST_TIMEOUT), model,
                                      system, user, token_arg="max_completion_tokens")
        if provider == "gemini":
            client = OpenAI(api_key=key, base_url=GEMINI_BASE_URL, timeout=REQUEST_TIMEOUT)
            return _openai_compatible(client, model, system, user, token_arg="max_tokens")
    except Exception as exc:  # network, auth, rate limit, unknown model...
        # Only the error's class name: provider messages can echo request details.
        raise LLMUnavailable(f"LLM request failed: {type(exc).__name__}") from exc
    raise LLMUnavailable(f"Unknown provider {provider!r}")


def _anthropic(key: str, model: str, system: str, user: str) -> str:
    client = Anthropic(api_key=key, timeout=REQUEST_TIMEOUT)
    message = client.messages.create(
        model=model,
        max_tokens=settings.llm_max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in message.content if b.type == "text").strip()


def _openai_compatible(client: OpenAI, model: str, system: str, user: str, token_arg: str) -> str:
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        **{token_arg: settings.llm_max_tokens},
    )
    return (response.choices[0].message.content or "").strip()
