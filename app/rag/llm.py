"""Claude client (Anthropic SDK). Tests replace `generate` with a fake."""
from anthropic import Anthropic

from app.config import settings


class LLMUnavailable(Exception):
    """No API key configured, or the LLM call failed."""


def generate(system: str, user: str) -> str:
    if not settings.anthropic_api_key:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set")
    try:
        client = Anthropic(api_key=settings.anthropic_api_key)
        message = client.messages.create(
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except Exception as exc:  # network, auth, rate limit...
        raise LLMUnavailable(f"LLM request failed: {type(exc).__name__}") from exc
    return "".join(b.text for b in message.content if b.type == "text").strip()
