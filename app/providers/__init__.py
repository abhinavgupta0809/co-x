"""The Provider seam: everything that turns text into embeddings, graph
extractions, completions and briefs goes through one of two adapters.

- "openai": the original OpenAI calls and prompts (needs OPENAI_API_KEY).
- "offline": deterministic, stdlib-only rules. No network, no key.

Callers use get_provider(). The choice comes from app.config.provider_name().
The result is cached; tests that change COX_PROVIDER call
get_provider.cache_clear().
"""

import functools
from typing import Protocol

from app.config import provider_name
from app.graph.models import GraphExtraction
from app.ingestion.models import Document


class Provider(Protocol):
    name: str    # "openai" | "offline"
    model: str   # display label, e.g. "gpt-6-luna" or "offline-rules-v1"

    def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, same order. Empty input gives []."""
        ...

    def complete(self, prompt: str) -> str:
        """Free-text completion for a prompt."""
        ...

    def extract_graph(self, chunk: Document) -> GraphExtraction:
        """Entities and relationships for one chunk. Every relationship's
        source_chunk_id is chunk.id."""
        ...

    def synthesize(self, question: str, evidence: list[dict], context: dict | None = None) -> dict:
        """Brief from evidence items {"chunk_id", "source", "label", "text",
        "graph_context"}. Returns answer, key_points, risks, action_items,
        sources and cited_chunk_ids, always all six. cited_chunk_ids is a
        subset of the evidence chunk ids.

        context is chat's {"pins": [{"id", "kind", "author", "text"}],
        "messages": [{"author", "text"}]}: background, never evidence. With
        it, the result also has "covered" (bool), true only if the evidence
        or a pin answers the question, and cited_chunk_ids may also hold pin
        ids. With context=None the result and (for OpenAI) the prompt are
        exactly what they were before chat existed."""
        ...

    def write_break_queries(self, schema_text: str, metric: dict, baseline: float,
                            values: list, day: int) -> list:
        """Up to 3 {"title", "sql", "chart"} SQL queries investigating a break
        in `metric`, from the database schema, the metric's baseline and its
        daily values [(iso date, value)] up to story day `day`. The result is
        untrusted model output; callers check it. Offline returns []."""
        ...


@functools.cache
def get_provider() -> Provider:
    name = provider_name()

    if name == "offline":
        from app.providers.offline_provider import OfflineProvider

        return OfflineProvider()

    from app.providers.openai_provider import OpenAIProvider

    return OpenAIProvider()
