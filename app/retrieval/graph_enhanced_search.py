# adds retrieval_methods and graph_context fields to search results.

import re

import networkx as nx

from app.retrieval.hybrid_search import hybrid_search
from app.retrieval.vector_store import get_collection, scope_filter

from app.retrieval.ranking import rank_chunks_by_relevance


def graph_enhanced_search(
    query: str,
    scope,
    graph: nx.MultiDiGraph,
    top_k: int = 5,
    max_graph_chunks: int = 10,
) -> list[dict]:
    """
    Combine hybrid search with one-hop knowledge graph expansion.

    Returns original hybrid results plus additional chunks
    discovered through connected graph relationships.

    `graph` must be built from the scope's visible chunks only (see
    app.retrieval.scoped.scoped_graph); chunks fetched through it are
    filtered by the scope again anyway.
    """

    # 1. Run our existing hybrid search, within the scope
    hybrid_results = hybrid_search(
        query=query,
        scope=scope,
        top_k=top_k,
    )

    # 2. The caller passes the scope's graph

    # Store results by chunk ID to avoid duplicates
    combined = {}

    for result in hybrid_results:
        combined[result["id"]] = {
            **result,
            "retrieval_methods": ["hybrid"],
            "graph_context": [],
        }

    # 3. Find graph entities mentioned in hybrid results
    matched_entities = set()

    for result in hybrid_results:
        text = result["text"].casefold()

        for entity_name in graph.nodes:
            entity_name_lower = entity_name.casefold()

            # Match complete entity names, not partial words
            pattern = (
                r"(?<!\w)"
                + re.escape(entity_name_lower)
                + r"(?!\w)"
            )

            if re.search(pattern, text):
                matched_entities.add(entity_name)

    # 4. Explore relationships connected to those entities
    graph_chunk_context = {}

    # Sorted, so the order never depends on the process's hash seed.
    for entity_name in sorted(matched_entities):

        # Look at both incoming and outgoing relationships
        connected_edges = list(
            graph.in_edges(entity_name, data=True)
        ) + list(
            graph.out_edges(entity_name, data=True)
        )

        for source, target, data in connected_edges:

            chunk_id = data.get("source_chunk_id")

            if not chunk_id:
                continue

            context = {
                "matched_entity": entity_name,
                "source_entity": source,
                "relationship": data.get("relationship"),
                "target_entity": target,
                "evidence": data.get("evidence"),
                "confidence": data.get("confidence"),
            }

            graph_chunk_context.setdefault(
                chunk_id, []
            ).append(context)


    # check 2
    # Remove duplicate graph connections for each source chunk
    for chunk_id, contexts in graph_chunk_context.items():

        unique_contexts = {}

        for context in contexts:

            # Two graph traversals may discover the same edge.
            # Use its actual relationship and evidence to identify it.
            key = (
                context["source_entity"],
                context["relationship"],
                context["target_entity"],
                context["evidence"],
            )

            unique_contexts[key] = context

        graph_chunk_context[chunk_id] = [
            unique_contexts[key]
            for key in sorted(unique_contexts, key=lambda k: tuple(str(v) for v in k))
        ]


    # 5. Fetch every graph-discovered chunk the scope can read, rank them all
    # by relevance to the question (ties by id), and keep the best ones. Ranking
    # before the cut, not after, means which chunks survive depends only on the
    # question and the chunks, never on the order the graph was walked in.
    candidate_ids = sorted(
        chunk_id
        for chunk_id in graph_chunk_context
        if chunk_id not in combined
    )

    graph_only = []

    if candidate_ids and max_graph_chunks > 0:

        collection = get_collection()

        retrieved = collection.get(
            ids=candidate_ids,
            where=scope_filter(scope),
            include=["documents", "metadatas"],
        )

        graph_only = [
            {
                "id": chunk_id,
                "text": retrieved["documents"][index],
                "metadata": retrieved["metadatas"][index],
                "retrieval_methods": ["graph"],
                "graph_context": list(graph_chunk_context[chunk_id]),
            }
            for index, chunk_id in enumerate(retrieved["ids"])
        ]

    ranked_graph_results = sorted(
        rank_chunks_by_relevance(query=query, chunks=graph_only),
        key=lambda chunk: (-chunk["relevance_score"], chunk["id"]),
    )[:max_graph_chunks]

    # 6. The graph context of hybrid results
    for chunk_id, contexts in graph_chunk_context.items():

        if chunk_id in combined:
            result = combined[chunk_id]

            if "graph" not in result["retrieval_methods"]:
                result["retrieval_methods"].append("graph")

            result["graph_context"].extend(contexts)

    # 7. Hybrid results first, then the ranked graph discoveries
    hybrid_results = list(combined.values())

    return hybrid_results + ranked_graph_results
