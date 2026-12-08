# user prompts a question:
# 1. convert question into a vector using the embedding model.
# 2. ask ChromaDB to find vectors closest to that question vector,
#    among the chunks the scope may read only.
# 3. retrieve corresponding text chunks.
# 4. return chunks, their metadata and similarity distance.

from app.retrieval.embeddings import generate_embeddings
from app.retrieval.vector_store import get_collection, scope_filter, visible_ids


def semantic_search(
    query: str,
    scope,
    top_k: int = 5,
) -> list[dict]:
    """
    Search the vector database for chunks semantically related to the
    user's query. The scope filter runs inside the query, so hidden chunks
    can never crowd a visible one out of the top k.
    """

    # An empty scope reads nothing: don't embed, don't query.
    visible_count = len(visible_ids(scope))

    if visible_count == 0:
        return []

    # 1. Convert the user's question into an embedding
    query_embedding = generate_embeddings([query])[0]

    # 2. Search for the most similar vectors among visible chunks
    wanted = min(top_k, visible_count)
    collection = get_collection()
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=wanted,
        where=scope_filter(scope),
        include=["documents", "metadatas", "distances"],
    )

    # Chroma's filtered HNSW search is approximate: when the filter keeps a
    # tiny share of the index (a few visible chunks among many hidden ones)
    # it can return fewer than `wanted`, even none. We know exactly how many
    # visible chunks exist, so a short answer is a miss: rank them exactly.
    if len(results["ids"][0]) < wanted:
        results = _exact_search(collection, query_embedding, scope, wanted)

    # 3. Convert database results into a clean structure
    search_results = []

    for index in range(len(results["ids"][0])):

        search_results.append({
            "id": results["ids"][0][index],
            "text": results["documents"][0][index],
            "metadata": results["metadatas"][0][index],
            "distance": results["distances"][0][index],
        })

    return search_results


def _exact_search(collection, query_embedding, scope, wanted: int) -> dict:
    """Brute-force nearest visible chunks, shaped like collection.query()'s result.

    Uses squared L2 distance, the collection's default metric, so distances
    match what the HNSW path returns.
    """

    rows = collection.get(
        where=scope_filter(scope),
        include=["documents", "metadatas", "embeddings"],
    )

    scored = []
    for index, embedding in enumerate(rows["embeddings"]):
        distance = sum((a - b) ** 2 for a, b in zip(embedding, query_embedding))
        scored.append((distance, rows["ids"][index], index))
    scored.sort(key=lambda item: (item[0], item[1]))
    scored = scored[:wanted]

    return {
        "ids": [[rows["ids"][i] for _, _, i in scored]],
        "documents": [[rows["documents"][i] for _, _, i in scored]],
        "metadatas": [[rows["metadatas"][i] for _, _, i in scored]],
        "distances": [[distance for distance, _, _ in scored]],
    }
