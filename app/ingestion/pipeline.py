import json
from datetime import datetime, timezone

from app.config import ingest_record_path, prebuilt_stamp_path, sample_data_dir

from app.ingestion.collection_loader import load_all_documents
from app.ingestion.models import Document
from app.processing.chunking import chunk_documents
from app.processing.deduplication import detect_duplicates

from app.retrieval.embeddings import generate_embeddings
from app.retrieval.vector_store import reset_collection, save_documents
from app.retrieval.keyword_search import build_keyword_index
from app.retrieval.scoped import clear_graph_cache

from app.graph.extractor import extract_graph_from_chunk
from app.graph.entity_resolution import resolve_extractions
from app.graph.graph_builder import build_graph
from app.graph.storage import (
    save_extraction,
    load_extraction,
)

# The Project Orion sample data is a test fixture: one team collection, day 1.
# Its collection row exists only where a test adds it, so in the app nobody
# can read it.
ORION_COLLECTION_ID = "orion"
ORION_DAY = 1


def _check_access_metadata(documents: list[Document]):
    """Every chunk must say which collection it belongs to and its story day,
    or scoped queries could never read it (or, worse, someone could later
    read it without a rule). Refuse the whole batch otherwise."""

    for document in documents:
        collection_id = document.metadata.get("collection_id")
        day = document.metadata.get("day")

        if not isinstance(collection_id, str) or not collection_id:
            raise ValueError(f"{document.id}: metadata needs a collection_id")

        if not isinstance(day, int) or isinstance(day, bool):
            raise ValueError(f"{document.id}: metadata needs an integer day")


def index_documents(documents: list[Document]) -> dict:
    """
    Chunk, embed, index and extract a graph from documents that carry
    collection_id and day. Returns the counts. No global graph is saved:
    graphs are built per scope at read time.
    """

    _check_access_metadata(documents)

    # 1. Chunk documents
    chunks = chunk_documents(documents)
    print(f"Chunks created: {len(chunks)}")

    # 2. Detect duplicates (within a collection only)
    chunks = detect_duplicates(chunks)

    unique_chunks = [
        chunk for chunk in chunks
        if not chunk.metadata["is_duplicate"]
    ]

    print(f"Unique chunks: {len(unique_chunks)}")

    # 3. Generate embeddings and populate vector database
    embeddings = generate_embeddings([
        chunk.text for chunk in unique_chunks
    ])

    # The keyword index below is rebuilt from scratch, so the vector store
    # starts empty too: both always hold exactly the same chunks.
    reset_collection()

    vector_count = save_documents(
        unique_chunks,
        embeddings
    )

    print(f"Vector database records: {vector_count}")

    # 4. Build keyword search index
    build_keyword_index(unique_chunks)

    # 5. Extract graph information, one cached extraction per chunk
    extractions = []

    for chunk in unique_chunks:
        extraction = load_extraction(chunk.id)

        if extraction is None:
            extraction = extract_graph_from_chunk(chunk)
            save_extraction(extraction, chunk.id)

        extractions.append(extraction)

    # 6. Count what a graph over everything would hold (for the ingest record
    #    only; nothing is saved or served from it)
    graph = build_graph(resolve_extractions(extractions))

    # Graphs cached for a scope may predate these chunks.
    clear_graph_cache()

    # This index no longer matches any prebuilt file; forget which one was
    # loaded so the next boot restores it.
    prebuilt_stamp_path().unlink(missing_ok=True)

    return {
        "documents_loaded": len(documents),
        "chunks_created": len(chunks),
        "unique_chunks": len(unique_chunks),
        "vector_records": vector_count,
        "keyword_records": len(unique_chunks),
        "graph_nodes": graph.number_of_nodes(),
        "graph_relationships": graph.number_of_edges(),
    }


def initialize_sample_data():
    """
    Load, process, index, and graph the Project Orion sample data,
    tagged as one team collection on day 1.
    """

    documents = load_all_documents(sample_data_dir())
    print(f"Documents loaded: {len(documents)}")

    for document in documents:
        document.metadata["collection_id"] = ORION_COLLECTION_ID
        document.metadata["day"] = ORION_DAY

    from app.providers import get_provider

    result = {
        "status": "success",
        **index_documents(documents),
        "provider": get_provider().name,
        "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    # Record this run, so GET /status can report it after a restart
    save_ingest_record(result)

    return result


def save_ingest_record(result: dict):
    path = ingest_record_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(result, file, indent=2)
