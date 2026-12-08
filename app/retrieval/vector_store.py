import json
import threading
from pathlib import Path

import chromadb

from app.config import storage_root
from app.ingestion.models import Document


# Where ChromaDB stores its database. One folder per provider (see app/config.py).
def db_path() -> Path:
    return storage_root() / "chroma_db"

COLLECTION_NAME = "co_x_documents"

# One client per storage path, created under a lock. FastAPI serves requests on
# a thread pool, and two threads building a PersistentClient at the same time
# race inside Chroma's process-wide system cache ("Could not connect to tenant
# default_tenant"). The browser triggers this on every cold start, because
# /status and a view's first request land together.
_clients: dict[str, "chromadb.ClientAPI"] = {}
_clients_lock = threading.Lock()


def _client_for(path: Path):
    key = str(path)
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            path.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=key)
            _clients[key] = client
        return client


def scope_filter(scope) -> dict:
    """Chroma `where` for a Scope: visible collections, dated on or before its day.

    Callers must not pass an empty scope: Chroma rejects an empty $in, and an
    empty scope means "read nothing", so return early instead.
    """

    return {"$and": [
        {"collection_id": {"$in": sorted(scope.collection_ids)}},
        {"day": {"$lte": int(scope.day)}},
    ]}


def visible_ids(scope) -> list[str]:
    """Ids of every chunk the scope may read. Empty if nothing is indexed."""

    if not scope.collection_ids or not db_path().exists():
        return []

    return get_collection().get(where=scope_filter(scope), include=[])["ids"]


def get_collection():
    """
    Connect to persistent ChromaDB storage
    and return our document collection.
    """

    client = _client_for(db_path())

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={
            "description": "Co-X document chunks"
        },
    )

    return collection


def reset_collection():
    """Drop every stored chunk and return a fresh, empty collection."""

    client = _client_for(db_path())

    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass  # nothing stored yet

    return get_collection()


def prepare_metadata(document: Document) -> dict:
    """
    Convert metadata into a format ChromaDB accepts.
    """

    metadata = document.metadata.copy()

    # Chroma metadata supports primitive values.
    # Convert lists/dictionaries into JSON strings.
    for key, value in metadata.items():

        if isinstance(value, (list, dict)):
            metadata[key] = json.dumps(value)

        elif value is None:
            metadata[key] = ""

    # Add standard fields
    metadata["source"] = document.source
    metadata["source_type"] = document.source_type

    if document.timestamp:
        metadata["timestamp"] = document.timestamp

    if document.author:
        metadata["author"] = document.author

    return metadata


def save_documents(
    documents: list[Document],
    embeddings: list[list[float]],
):
    """
    Store document chunks and their vectors in ChromaDB.
    """

    if len(documents) != len(embeddings):
        raise ValueError(
            "Number of documents and embeddings must match."
        )

    collection = get_collection()

# add inserts new records, and may complain if an ID already exists.
# upsert inserts new records or updates an existing record with the same ID.

    collection.upsert(
        ids=[
            document.id
            for document in documents
        ],
        documents=[
            document.text
            for document in documents
        ],
        metadatas=[
            prepare_metadata(document)
            for document in documents
        ],
        embeddings=embeddings,
    )

    return collection.count()
