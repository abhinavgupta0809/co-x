from fastapi import APIRouter, Depends, HTTPException

from app.access.scope import Scope, request_scope
from app.api import knowledge

router = APIRouter()

PREVIEW_CHARS = 220


@router.get("/chunks")
def list_chunks(scope: Scope = Depends(request_scope)):
    chunks = [
        {
            "id": record["id"],
            "source": record["source"],
            "source_type": record["source_type"],
            "label": record["label"],
            "author": record["author"],
            "timestamp": record["timestamp"],
            "preview": record["text"][:PREVIEW_CHARS],
            "chars": len(record["text"]),
        }
        for record in knowledge.all_chunks(scope)
    ]

    return {"indexed": knowledge.is_indexed(), "chunks": chunks}


@router.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: str, scope: Scope = Depends(request_scope)):
    record = knowledge.get_chunk(chunk_id, scope)

    # A hidden chunk gets exactly the same answer as one that doesn't exist.
    if record is None:
        raise HTTPException(status_code=404, detail=f"Chunk not found: {chunk_id}")

    return record
