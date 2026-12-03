"""Claude client (Anthropic SDK). Tests replace `generate` with a fake."""
from anthropic import Anthropic

from app.config import settings

# Models a company admin may choose. The id is sent to the Anthropic API as-is, so only
# values from this list are ever accepted (never free text).
AVAILABLE_MODELS: dict[str, str] = {
    "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, lowest cost)",
    "claude-sonnet-5-5": "Claude Sonnet 5.5 (balanced)",
    "claude-opus-5-5": "Claude Opus 5.5 (most capable)",
    "claude-fable-5-2": "Claude Fable 5.2",
}


class LLMUnavailable(Exception):
    """No API key configured, or the LLM call failed."""


def generate(system: str, user: str, model: str | None = None) -> str:
    """`model` is the project's choice; None means the server default."""
    if not settings.anthropic_api_key:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set")
    try:
        client = Anthropic(api_key=settings.anthropic_api_key)
        message = client.messages.create(
            model=model or settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except Exception as exc:  # network, auth, rate limit...
        raise LLMUnavailable(f"LLM request failed: {type(exc).__name__}") from exc
    return "".join(b.text for b in message.content if b.type == "text").strip()
