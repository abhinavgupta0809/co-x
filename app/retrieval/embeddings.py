from app.providers import get_provider
from app.providers.openai_provider import EMBEDDING_MODEL  # noqa: F401  (kept for old imports)


def generate_embeddings(texts: list[str]) -> list[list[float]]:
    """
    Convert a list of text strings into numerical vectors,
    using the active provider.
    """

    if not texts:
        return []

    return get_provider().embed(texts)
