"""Read-only access to the indexed knowledge base, for the HTTP routes.

Content (chunks and the graph) is read only through app.retrieval.scoped, for
the caller's Scope. is_indexed and last_ingest describe the index as a whole
and carry no content. Nothing here writes, and nothing creates storage folders
as a side effect of a GET.
"""

import json
from datetime import datetime, timezone

from app.access.scope import Scope
from app.config import ingest_record_path
from app.providers import get_provider
from app.retrieval import vector_store
from app.retrieval.scoped import scoped_chunk, scoped_chunks, scoped_graph
from app.synthesis.answer_generator import chunk_label

# The parts of an ingest record a member may see. The counts cover every
# collection, including ones the member can't read, so only the admin gets them.
MEMBER_INGEST_FIELDS = ("status", "provider", "ingested_at")


def provider_info() -> dict:
    """Active provider's name and display model."""

    provider = get_provider()
    return {"provider": provider.name, "model": provider.model}


def is_indexed() -> bool:
    """True once chunks are in the vector DB (whether or not the caller may read any)."""

    if not vector_store.db_path().exists():
        return False

    return vector_store.get_collection().count() > 0


def last_ingest(full: bool) -> dict | None:
    """The last ingest record. Without `full`, only MEMBER_INGEST_FIELDS."""

    path = ingest_record_path()

    if not path.exists():
        return None

    with path.open("r", encoding="utf-8") as file:
        record = json.load(file)

    if full:
        return record

    return {key: record[key] for key in MEMBER_INGEST_FIELDS if key in record}


# Chroma stores None as "" and lists/dicts as JSON strings (see
# vector_store.prepare_metadata). Undo both so the API returns plain values.
def _clean_metadata(metadata: dict | None) -> dict:
    cleaned = {}

    for key, value in (metadata or {}).items():
        if value == "":
            value = None
        elif isinstance(value, str) and value[:1] in "[{":
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        cleaned[key] = value

    return cleaned


def _chunk_record(chunk_id: str, text: str, metadata: dict | None) -> dict:
    metadata = _clean_metadata(metadata)

    return {
        "id": chunk_id,
        "source": metadata.get("source"),
        "source_type": metadata.get("source_type"),
        "label": chunk_label(metadata, fallback=chunk_id),
        "author": metadata.get("author"),
        "timestamp": metadata.get("timestamp"),
        "text": text,
        "metadata": metadata,
    }


def _sort_key(record: dict):
    timestamp = record["timestamp"]

    if not timestamp:
        return (1, datetime.max.replace(tzinfo=timezone.utc), record["id"])

    moment = datetime.fromisoformat(timestamp)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    return (0, moment, record["id"])


def all_chunks(scope: Scope) -> list[dict]:
    """Every chunk the scope may read, sorted by timestamp then id, undated ones last."""

    records = [
        _chunk_record(chunk["id"], chunk["text"], chunk["metadata"])
        for chunk in scoped_chunks(scope)
    ]

    return sorted(records, key=_sort_key)


def get_chunk(chunk_id: str, scope: Scope) -> dict | None:
    """One chunk, or None when it's missing or hidden (callers can't tell which)."""

    chunk = scoped_chunk(chunk_id, scope)

    if chunk is None:
        return None

    return _chunk_record(chunk["id"], chunk["text"], chunk["metadata"])


def graph_view(scope: Scope) -> dict:
    """The scope's graph as nodes (with degree) and numbered relationships."""

    graph = scoped_graph(scope)

    relationships = [
        {
            "id": index,
            "source": source,
            "target": target,
            "relationship": data.get("relationship"),
            "evidence": data.get("evidence"),
            "source_chunk_id": data.get("source_chunk_id"),
            "confidence": data.get("confidence"),
        }
        for index, (source, target, data) in enumerate(graph.edges(data=True))
    ]

    degree: dict[str, int] = {}
    for rel in relationships:
        for end in (rel["source"], rel["target"]):
            degree[end] = degree.get(end, 0) + 1

    nodes = [
        {
            "id": node,
            "entity_type": data.get("entity_type"),
            "description": data.get("description") or "",
            "degree": degree.get(node, 0),
        }
        for node, data in graph.nodes(data=True)
    ]
    nodes.sort(key=lambda node: (-node["degree"], node["id"]))

    return {"nodes": nodes, "relationships": relationships}
