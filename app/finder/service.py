"""Past-work finder (spec section 9). Code only: no model call, no embedding.

Draft topics come from a fixed keyword map. A candidate is a document in the
viewer's scope that shares a topic with the draft and has an authored outcome
that has been reached by the story day. Documents rank newly visible first,
then by shared topics, then by how recent the outcome is.
"""

import json
import re

from sqlalchemy import delete, select

from app.access.scope import Scope, personal_room, visible_scope
from app.access.session import Viewer
from app.retrieval.scoped import scoped_chunks
from app.store import repo, schema
from app.store.db import app_engine

MAX_RESULTS = 5
SEEN_PREFIX = repo.SEEN_PREFIX   # state key prefix, one per member

# Fixed keyword to topic map (topic names come from the manifest).
KEYWORD_TOPICS = {
    "fee": ["fees"], "fees": ["fees"], "pricing": ["fees", "seller_pricing"],
    "price": ["seller_pricing"], "prices": ["seller_pricing"],
    "seller": ["seller_pricing", "seller_community"],
    "sellers": ["seller_pricing", "seller_community"],
    "buyer": ["fee_display"], "buyers": ["fee_display"],
    "checkout": ["checkout"], "rollback": ["rollback"], "revert": ["rollback"],
    "rival": ["rival"], "rivals": ["rival"], "competitor": ["rival"],
    "competitors": ["rival"], "ebay": ["rival"], "etsy": ["rival"], "thredup": ["rival"],
    "campaign": ["campaign"], "launch": ["launch"], "conversion": ["conversion"],
    "revenue": ["revenue"], "forecast": ["finance_model"], "model": ["finance_model"],
    "rebate": ["rebate"], "payout": ["payouts"], "payouts": ["payouts"],
    "incident": ["incident"], "retro": ["retro"], "board": ["board"],
    "rounding": ["rounding"], "experiment": ["experiment"],
}
_WORD = re.compile(r"[a-z0-9]+")


def draft_topics(text: str) -> set[str]:
    topics: set[str] = set()
    for word in _WORD.findall((text or "").lower()):
        topics.update(KEYWORD_TOPICS.get(word, ()))
    return topics


def _documents(scope: Scope) -> dict[str, dict]:
    """One entry per document: its metadata and its first chunk's id."""
    docs: dict[str, dict] = {}
    for chunk in scoped_chunks(scope):
        meta = chunk["metadata"]
        doc_id = meta.get("original_document_id") or chunk["id"].rsplit("_chunk_", 1)[0]
        index = int(meta.get("chunk_index") or 0)
        if doc_id not in docs or index < docs[doc_id]["index"]:
            docs[doc_id] = {"meta": meta, "index": index, "chunk_id": chunk["id"]}
    return docs


def _reached(meta: dict, day: int) -> bool:
    """True when the document has an authored outcome that's final by `day`."""
    outcome_day = meta.get("outcome_day")
    if not meta.get("outcome") or outcome_day in (None, ""):
        return False
    try:
        return int(outcome_day) <= day
    except (TypeError, ValueError):
        return False


def baseline_ids(viewer: Viewer, day: int) -> set[str]:
    """Every document with a reached outcome in the viewer's scope today, whatever the
    draft says. A member's first finder call saves these as already seen, so nothing
    is New until something new turns up (shared, or its outcome day arrives)."""
    scope = visible_scope(viewer.member_key, personal_room(viewer.member_key), day)
    return {doc_id for doc_id, doc in _documents(scope).items() if _reached(doc["meta"], day)}


def find_past_work(viewer: Viewer, draft_text: str, day: int, seen: set[str]) -> list[dict]:
    topics = draft_topics(draft_text)
    if not topics:
        return []
    scope = visible_scope(viewer.member_key, personal_room(viewer.member_key), day)
    ranked = []
    for doc_id, doc in _documents(scope).items():
        meta = doc["meta"]
        if not _reached(meta, day):
            continue
        shared = topics & set(json.loads(meta.get("topics") or "[]"))
        if not shared:
            continue
        is_new = doc_id not in seen
        ranked.append(((not is_new, -len(shared), -int(meta["outcome_day"]), doc_id), {
            "id": doc_id, "title": meta.get("title") or doc_id, "outcome": meta["outcome"],
            "owner": meta.get("owner"), "link": f"/app/#sources?chunk={doc['chunk_id']}",
            "is_new": is_new}))
    ranked.sort(key=lambda pair: pair[0])
    return [item for _, item in ranked[:MAX_RESULTS]]


def load_seen(member_key: str) -> set[str] | None:
    """The ids this member has been shown, or None before their first finder call."""
    with app_engine().connect() as conn:
        value = conn.execute(select(schema.state.c.value)
                             .where(schema.state.c.key == SEEN_PREFIX + member_key)).scalar()
    return set(json.loads(value)) if value is not None else None


def save_seen(member_key: str, ids: set[str]) -> None:
    key, value = SEEN_PREFIX + member_key, json.dumps(sorted(ids))
    with app_engine().begin() as conn:
        conn.execute(delete(schema.state).where(schema.state.c.key == key))
        conn.execute(repo.insert(conn, schema.state).values(key=key, value=value))

