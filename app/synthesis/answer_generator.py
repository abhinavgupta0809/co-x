# takes 2 inputs
# 1. question: what the user wants to know
# 2. retrieved_chunks: the relevant documents returned by our retrieval pipeline.
#
# The prompt now lives in app/providers/openai_provider.py. The offline
# provider answers by quoting the evidence instead.

from app.providers import get_provider


def chunk_label(metadata: dict, fallback: str = "Unknown") -> str:
    """Readable name for a chunk: the email subject, "#channel · author" for
    Slack, otherwise the filename."""
    metadata = metadata or {}

    if metadata.get("subject"):
        return metadata["subject"]

    if metadata.get("channel"):
        author = metadata.get("author")
        channel = f"#{metadata['channel']}"
        return f"{channel} · {author}" if author else channel

    return metadata.get("filename") or metadata.get("source") or fallback


def build_evidence(retrieved_chunks: list[dict]) -> list[dict]:
    """Turn search results into the evidence items a Provider synthesizes from."""
    evidence = []

    for chunk in retrieved_chunks:
        metadata = chunk.get("metadata", {}) or {}
        chunk_id = chunk.get("id", "Unknown")
        evidence.append({
            "source": metadata.get("source", "Unknown"),
            "chunk_id": chunk_id,
            "label": chunk_label(metadata, fallback=chunk_id),
            "text": chunk.get("text", ""),
            "graph_context": chunk.get("graph_context", [])
        })

    return evidence


def generate_answer(question: str, retrieved_chunks: list[dict]) -> dict:
    """
    Generate an evidence-based answer using retrieved documents.

    Returns answer, key_points, risks, action_items, sources and
    cited_chunk_ids (always all six).
    """

    evidence = build_evidence(retrieved_chunks)

    return get_provider().synthesize(question, evidence)
