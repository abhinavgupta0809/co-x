"""The inside half of a news card: what the company already knows, at view time.

Candidates are chunks the scope may read (so level and story day apply), grouped
into documents, that share a topic with the news item. Two documents are quoted:
the viewer's own best match first, if they own one, then the best of the rest by
similarity. Nothing here is stored, so un-sharing needs no cleanup, and nothing
here calls a model.
"""

import json
import math
import re

from app.access.scope import Scope, visible_scope
from app.config import provider_name
from app.news import store
from app.retrieval import vector_store
from app.retrieval.scoped import scoped_chunks
from app.store import repo
from app.store.db import app_engine

MAX_QUOTES = 2
QUOTE_MAX = 220
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[a-z0-9]+")


def _topics(metadata: dict) -> set[str]:
    raw = metadata.get("topics")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    return set(raw or [])


def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _vectors(it: dict, chunks: list[dict]) -> tuple[list[float], list[list[float]]]:
    """The item vector and one vector per chunk, from the same space.

    With a stored embedding for the active provider the chunks' stored
    embeddings are used. Otherwise both sides are the local offline embedding,
    so a view never calls a model.
    """
    provider = provider_name()
    stored = store.item_vector(it, provider)
    if stored is not None:
        got = vector_store.get_collection().get(ids=[c["id"] for c in chunks], include=["embeddings"])
        by_id = {i: list(v) for i, v in zip(got["ids"], got["embeddings"])}
        if all(c["id"] in by_id and len(by_id[c["id"]]) == len(stored) for c in chunks):
            return stored, [by_id[c["id"]] for c in chunks]
    return (store.offline_vector(store.item_text(it)),
            [store.offline_vector(c["text"]) for c in chunks])


def _excerpt(text: str, it: dict) -> str:
    wanted = set(_WORD.findall(store.item_text(it).lower())) - {"the", "a", "of", "and", "to", "in"}
    best, best_score = "", -1
    for sentence in _SENTENCE.split(text):
        sentence = sentence.strip()
        if len(sentence) < 30:
            continue
        score = len(wanted & set(_WORD.findall(sentence.lower())))
        if score > best_score:
            best, best_score = sentence, score
    best = best or text.strip()
    return best if len(best) <= QUOTE_MAX else best[:QUOTE_MAX - 1].rstrip() + "…"


def inside_from_chunks(it: dict, member_key: str | None, chunks: list[dict]) -> list[dict]:
    wanted = set(it["topics"])
    pool = [c for c in chunks if wanted & _topics(c["metadata"])]
    if not pool:
        return []
    item_vec, vectors = _vectors(it, pool)
    docs: dict[str, dict] = {}
    for chunk, vec in zip(pool, vectors):
        md = chunk["metadata"]
        doc_id = md.get("original_document_id") or chunk["id"]
        score = _cosine(item_vec, vec)
        if doc_id not in docs or score > docs[doc_id]["score"]:
            docs[doc_id] = {"doc_id": doc_id, "chunk_id": chunk["id"], "title": md.get("title", doc_id),
                            "collection_id": md.get("collection_id"), "owner": md.get("owner"),
                            "day": md.get("day"), "score": score, "text": chunk["text"],
                            "own": bool(member_key) and md.get("owner") == member_key}
    ranked = sorted(docs.values(), key=lambda d: (-d["score"], d["doc_id"]))
    chosen = []
    own = next((d for d in ranked if d["own"]), None)
    if own:
        chosen.append(own)
    chosen += [d for d in ranked if d is not own][:MAX_QUOTES - len(chosen)]
    names = {m.get("key"): m.get("name") for m in _members()}
    return [{"doc_id": d["doc_id"], "chunk_id": d["chunk_id"], "title": d["title"],
             "collection_id": d["collection_id"], "owner": d["owner"],
             "owner_name": names.get(d["owner"]), "day": d["day"], "own": d["own"],
             "score": round(d["score"], 4), "quote": _excerpt(d["text"], it)}
            for d in chosen]


def _members() -> list[dict]:
    from sqlalchemy import select
    from app.store import schema as t
    with app_engine().connect() as conn:
        return [dict(r) for r in conn.execute(select(t.members.c.key, t.members.c.name)).mappings()]


def scope_chunks(member_key: str | None, room: str, day: int) -> list[dict]:
    scope: Scope = visible_scope(member_key or repo.ADMIN_KEY, room, day)
    return scoped_chunks(scope)


def inside_half(it: dict, viewer, room: str, day: int) -> list[dict]:
    """Up to two quoted documents, the viewer's own best match first. `viewer`
    may be None for a room-wide card (a shared card), which has no "own"."""
    member_key = viewer.member_key if viewer else None
    return inside_from_chunks(it, member_key, scope_chunks(member_key, room, day))
