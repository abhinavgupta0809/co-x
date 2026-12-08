import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from app.access.scope import Scope, request_scope
from app.access.session import Viewer, admin_only
from app.api import knowledge
from app.providers import get_provider
from app.retrieval.scoped import scoped_search
from app.synthesis.answer_generator import build_evidence

router = APIRouter()

EMPTY_KB_DETAIL = "Knowledge base is empty. Run POST /ingest/sample-data first."


class BriefRequest(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


def _response_evidence(chunk: dict, item: dict) -> dict:
    """The provider's evidence item, plus the fields the UI shows next to it."""

    # Semantic hits carry Chroma metadata, keyword hits carry the FTS JSON.
    # Both hold source_type, author and timestamp (Chroma stores None as "").
    metadata = chunk.get("metadata") or {}

    return {
        **item,
        "source_type": metadata.get("source_type"),
        "author": metadata.get("author") or None,
        "timestamp": metadata.get("timestamp") or None,
        "retrieval_methods": chunk.get("retrieval_methods", []),
    }


@router.post("/briefs/generate")
def generate_brief(request: BriefRequest, scope: Scope = Depends(request_scope),
                   _admin: Viewer = Depends(admin_only)):
    """Admin only. The app's screens no longer call this (chat is the one place the model
    writes, with per-member limits); the route stays for the original brief flow."""
    if not knowledge.is_indexed():
        raise HTTPException(status_code=409, detail=EMPTY_KB_DETAIL)

    started = time.perf_counter()
    provider = get_provider()

    # Only what the scope may read ever reaches the provider.
    retrieved = scoped_search(request.question, scope)
    evidence = build_evidence(retrieved)
    synthesis = provider.synthesize(request.question, evidence)

    # The contract says cited ids are a subset of the evidence ids. Enforce it
    # here too, so a model that cites something it wasn't shown can't leak.
    evidence_ids = {item["chunk_id"] for item in evidence}

    return {
        **synthesis,
        "cited_chunk_ids": [cid for cid in synthesis["cited_chunk_ids"] if cid in evidence_ids],
        "evidence": [_response_evidence(chunk, item) for chunk, item in zip(retrieved, evidence)],
        "provider": provider.name,
        "model": provider.model,
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
    }
