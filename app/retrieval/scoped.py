"""Retrieval limited to a Scope. Every content read in the app goes through here.

The scope's filter runs inside each query (Chroma `where`, FTS5 `WHERE`), never
as a post-filter on a top k, so a visible chunk is never crowded out by hidden
ones and nothing hidden is ever handed to a caller.

There is no stored global graph. scoped_graph builds one per scope from copies
of the visible chunks' extractions, so a node's name and description can only
come from chunks the scope may read.
"""

import functools

import networkx as nx

from app.access.scope import Scope
from app.config import storage_root
from app.graph.entity_resolution import resolve_extractions
from app.graph.graph_builder import build_graph
from app.graph.storage import load_extraction
from app.retrieval import vector_store
from app.retrieval.graph_enhanced_search import graph_enhanced_search

GRAPH_CACHE_SIZE = 64


def _records(stored: dict) -> list[dict]:
    return [
        {"id": chunk_id, "text": stored["documents"][index], "metadata": stored["metadatas"][index]}
        for index, chunk_id in enumerate(stored["ids"])
    ]


def _readable(scope: Scope) -> bool:
    return bool(scope.collection_ids) and vector_store.db_path().exists()


def scoped_chunks(scope: Scope) -> list[dict]:
    """Every chunk the scope may read, as {"id", "text", "metadata"} (Chroma metadata)."""

    if not _readable(scope):
        return []

    stored = vector_store.get_collection().get(
        where=vector_store.scope_filter(scope), include=["documents", "metadatas"])
    return _records(stored)


def scoped_chunk(chunk_id: str, scope: Scope) -> dict | None:
    """One chunk if the scope may read it. A hidden chunk and a missing one both give None."""

    if not _readable(scope):
        return None

    stored = vector_store.get_collection().get(
        ids=[chunk_id], where=vector_store.scope_filter(scope), include=["documents", "metadatas"])
    records = _records(stored)
    return records[0] if records else None


@functools.lru_cache(maxsize=GRAPH_CACHE_SIZE)
def _graph_for(root: str, collection_ids: frozenset[str], day: int) -> nx.MultiDiGraph:
    # root is part of the cache key only: a different storage is a different index.
    chunk_ids = sorted(vector_store.visible_ids(Scope(collection_ids, day)))

    # resolve_extractions fills in descriptions in place, so it works on copies.
    extractions = []
    for chunk_id in chunk_ids:
        extraction = load_extraction(chunk_id)
        if extraction is not None:
            extractions.append(extraction.model_copy(deep=True))

    return nx.freeze(build_graph(resolve_extractions(extractions)))


def scoped_graph(scope: Scope) -> nx.MultiDiGraph:
    """Knowledge graph built from the scope's visible chunks only. Frozen (read-only)."""

    return _graph_for(str(storage_root()), scope.collection_ids, scope.day)


def clear_graph_cache() -> None:
    """Called after an ingest, when the chunks behind a cached graph may have changed."""

    _graph_for.cache_clear()


def scoped_search(query: str, scope: Scope, top_k: int = 5, max_graph_chunks: int = 10) -> list[dict]:
    """Hybrid search plus one-hop graph expansion, within the scope."""

    if not scope.collection_ids:
        return []

    return graph_enhanced_search(
        query=query,
        scope=scope,
        graph=scoped_graph(scope),
        top_k=top_k,
        max_graph_chunks=max_graph_chunks,
    )


CHAT_MIN_WORDS = 6        # shorter chat lines ("Wednesday is after the cut.") carry no reasoning
CHAT_EXTRA_COLLECTIONS = 5   # pieces the spread step adds, preferred ones included
CHAT_PREFER_FLOOR = 40      # a preferred piece must rank in the fused top 40 (why: docs/DEMO.md)
RRF_K = 60                # the same constant hybrid_search uses
SPREADSHEETS = (".xlsx", ".xls", ".csv")


def is_narrative(metadata: dict) -> bool:
    """A document or meeting written as prose: where a reason is usually
    written down. Spreadsheets, emails and chat lines aren't."""
    source_type = str(metadata.get("source_type") or "")
    source = str(metadata.get("source") or "").lower()
    if "meeting" in source_type:
        return True
    return "document" in source_type and not source.endswith(SPREADSHEETS)


def chat_search(query: str, scope: Scope, top_k: int = 5,
                extra_collections: int = CHAT_EXTRA_COLLECTIONS,
                prefer: frozenset[str] = frozenset()) -> list[dict]:
    """scoped_search for chat answers, plus a spread step.

    A "why" answer often needs one piece from each of several people, and
    the hybrid top k can be crowded by one document (two chunks of the PRD)
    or a five-word chat line that happens to share the question's words.
    So: drop fragments under CHAT_MIN_WORDS words, then add pieces ranked
    like hybrid search (reciprocal rank fusion of the semantic and keyword
    ranks), but over every chunk the scope can read:

    1. each collection in `prefer` (what people shared into the room since
       its previous Co-X answer; see chat.service) that has no narrative item
       in the results yet gets its best narrative item, if that item ranks in
       the fused top CHAT_PREFER_FLOOR, so an unrelated share doesn't ride
       along;
    2. then collections not represented yet, in the order of their best
       chunk, one piece each.
    Both steps together add at most `extra_collections` pieces.

    A piece is the collection's best narrative item (a document or meeting,
    see is_narrative) when it has one, since a spreadsheet row, an email or a
    chat line rarely states a reason. Nothing scoped_search returned is
    dropped except fragments, `prefer` only ranks (a collection outside the
    scope is never read), and every read goes through the scope's filters.
    """
    from app.retrieval.keyword_search import keyword_search
    from app.retrieval.search import semantic_search

    results = [r for r in scoped_search(query, scope, top_k=top_k)
               if len(r["text"].split()) >= CHAT_MIN_WORDS]
    if extra_collections <= 0 or not scope.collection_ids:
        return results

    every = len(vector_store.visible_ids(scope))
    fused: dict[str, dict] = {}
    for ranked in (semantic_search(query, scope, top_k=every), keyword_search(query, scope, top_k=every)):
        for rank, r in enumerate(ranked, start=1):
            entry = fused.setdefault(r["id"], {"chunk": r, "score": 0.0})
            entry["score"] += 1 / (RRF_K + rank)

    def collection(r: dict) -> str | None:
        return (r.get("metadata") or {}).get("collection_id")

    have = {collection(r) for r in results}
    told = {collection(r) for r in results if is_narrative(r.get("metadata") or {})}
    seen = {r["id"] for r in results}
    order = [entry["chunk"] for entry in sorted(fused.values(), key=lambda e: (-e["score"], e["chunk"]["id"]))]
    position = {r["id"]: index for index, r in enumerate(order, start=1)}
    ranked = [r for r in order if r["id"] not in seen and len(r["text"].split()) >= CHAT_MIN_WORDS]
    # Each collection's best narrative item, by the same fusion, best first.
    narrative: dict[str, dict] = {}
    for r in ranked:
        if is_narrative(r.get("metadata") or {}):
            narrative.setdefault(collection(r), r)

    picks = [narrative[c] for c in narrative
             if c in prefer and c in scope.collection_ids and c not in told
             and position[narrative[c]["id"]] <= CHAT_PREFER_FLOOR][:extra_collections]
    have |= {collection(r) for r in picks}
    for r in ranked:
        if len(picks) >= extra_collections:
            break
        if collection(r) in have:
            continue
        have.add(collection(r))
        picks.append(narrative.get(collection(r), r))
    return results + [{**r, "retrieval_methods": ["spread"], "graph_context": []} for r in picks]
