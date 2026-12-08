"""Old entry points, kept for the scripts in legacy/.
They delegate to the active provider (see app/providers)."""

from app.providers import get_provider


def get_client():
    """The raw OpenAI client. Only meaningful with OPENAI_API_KEY set."""
    from app.providers.openai_provider import get_client as openai_client

    return openai_client()


def get_model():
    return get_provider().model


def ask_llm(prompt: str) -> str:
    return get_provider().complete(prompt)
