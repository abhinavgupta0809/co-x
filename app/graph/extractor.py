# Relationship model requires source_chunk_id
# we aren't asking the AI to generate IDs (intentional design decision)
# program knows which chunk the AI is reading
# so it should add the ID automatically
#
# The prompt and parsing now live in app/providers/openai_provider.py.
# The offline provider uses rules instead.

from app.graph.models import GraphExtraction
from app.providers import get_provider


def extract_graph_from_chunk(chunk) -> GraphExtraction:
    """
    Extract entities and relationships from a single document chunk.
    """

    return get_provider().extract_graph(chunk)
