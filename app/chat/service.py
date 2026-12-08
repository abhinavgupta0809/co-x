"""Team and personal chat: rooms, messages, pins, lineage and answers (spec 6, 7).

What a viewer sees in a room:
- A message, pin or lineage has the story day it was made on. Anything from
  after the current story day doesn't exist; moving the day forward brings it back.
- A Co-X answer stores its lineage: the collections of every evidence item it
  was given, plus the lineage of every message and pin it was given as context.
  If any of those collections isn't visible in the room right now, its body is
  HIDDEN for everyone, it feeds no later answer, and pins made from it vanish.
  Sharing again brings it all back. People's typed text has no lineage.
- A share to the team keeps lineage to other members' collections only:
  posting is consent for the sender's own.

Answering: post_message saves the person's message and a pending reply in one
transaction and hands the reply to the single worker (app.chat.queue).
run_answer retrieves within the asker's scope, adds headline metrics and the
room's context, synthesizes under a timeout, and saves only if the scope and
story day are unchanged, re-checked inside the saving transaction.
"""

import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone

from sqlalchemy import Integer, String, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.access.scope import TEAM_ROOM, Scope, personal_room, visible_scope, visible_scope_in
from app.access.session import Viewer
from app.chat import queue as chat_queue
from app.metrics.headline import pick_headline
from app.providers import get_provider
from app.retrieval.scoped import chat_search
from app.store import repo, schema as t
from app.store.db import app_engine
from app.synthesis.answer_generator import build_evidence

logger = logging.getLogger(__name__)

NOTHING = "Nothing shared with this room covers that."
HIDDEN = "Hidden: a source was un-shared"
THINKING = "Co-X is thinking"
ERROR_TEXT = "Co-X couldn't finish this answer. Try again."
RESTART_TEXT = "Co-X stopped when the server restarted. Try again."
DISCARDED_TEXT = ("A share level or the story day changed while Co-X was writing, "
                  "so this answer was thrown away. Try again.")

COX = "cox"
PIN_KINDS = ("decision", "fact", "open")
CONTEXT_MESSAGES, CONTEXT_PINS = 12, 20
MEMBER_DAILY, TEAM_DAILY = 40, 300
CHAT_TOP_K = 5
MENTION = re.compile(r"@co-x\b", re.IGNORECASE)
# A question about a reason. The numbers can show what changed, never why (spec 13).
WHY = re.compile(r"\bwhy\b|\bcaus|\breasons?\b|\bhow come\b|\bexplain", re.IGNORECASE)
PIN_LABEL = {"decision": "Pinned decision", "fact": "Pinned fact", "open": "Pinned open question"}
RETRYABLE = ("error", "discarded")

# Saving a question and queueing its reply happen under one lock, so the queue
# order is the posting order even when two people post at the same moment.
_post_lock = threading.Lock()


class LimitReached(Exception):
    """Too many answers today (HTTP 429)."""


class Conflict(Exception):
    """The message can't take that action in its current state (HTTP 409)."""


def answer_timeout() -> float:
    return float(os.getenv("COX_ANSWER_TIMEOUT", "45"))


def calendar_day() -> int:
    """Usage limits follow the real date (UTC), so moving the story day can't reset them."""
    return int(datetime.now(timezone.utc).strftime("%Y%m%d"))


# ---------------------------------------------------------------------------
# Small store helpers
# ---------------------------------------------------------------------------

def _next_rev(conn) -> int:
    """Bump the message cursor. Every message write calls this first, which
    also takes SQLite's write lock (and Postgres's row lock) for the transaction."""
    state = t.state.c
    bumped = conn.execute(update(t.state).where(state.key == "msg_rev")
                          .values(value=cast(cast(state.value, Integer) + 1, String)))
    if bumped.rowcount == 0:
        conn.execute(repo.insert(conn, t.state).values(key="msg_rev", value="0"))
        return _next_rev(conn)
    return int(conn.execute(select(state.value).where(state.key == "msg_rev")).scalar())


def _cursor(conn) -> int:
    value = conn.execute(select(t.state.c.value).where(t.state.c.key == "msg_rev")).scalar()
    return int(value or 0)


def _names(conn) -> dict[str, str]:
    names = {r.key: r.name for r in conn.execute(select(t.members.c.key, t.members.c.name))}
    return {**names, COX: "Co-X", repo.ADMIN_KEY: "Admin"}


def _lineages(conn, ids) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    if ids:
        mc = t.message_collections.c
        for r in conn.execute(select(mc.message_id, mc.collection_id).where(mc.message_id.in_(list(ids)))):
            out.setdefault(r.message_id, set()).add(r.collection_id)
    return out


def _row(conn, message_id: int):
    return conn.execute(select(t.messages).where(t.messages.c.id == message_id)).mappings().first()


def _hidden(lineage: set[str], scope: Scope) -> bool:
    return bool(lineage - scope.collection_ids)


def _insert_message(conn, **values) -> int:
    values.setdefault("status", "done")
    return conn.execute(t.messages.insert().values(rev=_next_rev(conn), **values)).inserted_primary_key[0]


def _save_lineage(conn, message_id: int, collections, parent_ids) -> None:
    for cid in sorted(collections):
        conn.execute(t.message_collections.insert().values(message_id=message_id, collection_id=cid))
    for pid in sorted(set(parent_ids)):
        conn.execute(t.message_parents.insert().values(message_id=message_id, parent_id=pid))


def lineage(message_id: int) -> set[str]:
    with app_engine().connect() as conn:
        return _lineages(conn, [message_id]).get(message_id, set())


def parents(message_id: int) -> set[int]:
    mp = t.message_parents.c
    with app_engine().connect() as conn:
        return {r.parent_id for r in conn.execute(select(mp.parent_id).where(mp.message_id == message_id))}


# ---------------------------------------------------------------------------
# Reading a room
# ---------------------------------------------------------------------------

def _view(row, lineage_ids: set[str], scope: Scope, names: dict) -> dict:
    if row["status"] == "deleted":
        return {"id": row["id"], "room": row["room"], "status": "deleted"}
    hidden = _hidden(lineage_ids, scope)
    view = {
        "id": row["id"], "room": row["room"], "author": row["author"],
        "author_name": names.get(row["author"], row["author"]), "kind": row["kind"],
        "status": row["status"], "day": row["day"], "body": HIDDEN if hidden else row["body"],
        "hidden": hidden, "reply_to": row["reply_to"], "shared_from": row["shared_from"],
        "created_at": repo.iso_utc(row["created_at"]),
        "can_retry": row["kind"] == COX and row["status"] in RETRYABLE,
    }
    if not hidden and row["kind"] == COX and row["status"] == "done" and row["payload"]:
        view.update(json.loads(row["payload"]))
    elif row["kind"] == "person" and row["payload"] and row["room"] == TEAM_ROOM:
        news_id = json.loads(row["payload"]).get("news_id")
        if news_id:
            from app.news.cards import shared_card    # imported here: news imports chat
            card = shared_card(news_id, scope.day)
            if card:
                view["news"] = card
    return view


def _room_rows(conn, room: str, day: int, after: int = 0):
    m = t.messages.c
    query = select(t.messages).where(m.room == room, m.day <= day)
    if after:
        query = query.where(func.coalesce(m.rev, 0) > after)
    else:
        query = query.where(m.status != "deleted")
    return conn.execute(query.order_by(m.id)).mappings().all()


def _pin_rows(conn, room: str, scope: Scope) -> list[tuple]:
    """(pin, message, lineage) for every visible pin in the room, newest first."""
    p, m = t.pins.c, t.messages.c
    rows = conn.execute(
        select(p.id, p.kind, p.member_key, p.day, p.message_id,
               m.author, m.body, m.kind.label("message_kind"))
        .join(t.messages, m.id == p.message_id)
        .where(p.room == room, m.status == "done", m.day <= scope.day,
               func.coalesce(p.day, 0) <= scope.day)
        .order_by(p.id.desc())).mappings().all()
    lineages = _lineages(conn, {r["message_id"] for r in rows})
    return [(r, lineages.get(r["message_id"], set())) for r in rows
            if not _hidden(lineages.get(r["message_id"], set()), scope)]


def _pin_view(row, names: dict) -> dict:
    return {"id": row["id"], "message_id": row["message_id"], "kind": row["kind"],
            "pinned_by": row["member_key"], "pinned_by_name": names.get(row["member_key"]),
            "author": row["author"], "author_name": names.get(row["author"], row["author"]),
            "text": row["body"], "day": row["day"]}


def scope_key(scope: Scope, reset_gen: int = 0) -> str:
    """Changes whenever what's hidden in the room could change (a level or the
    day), or the admin reset the demo (the old thread is gone)."""
    raw = f"{scope.day}|{','.join(sorted(scope.collection_ids))}|{reset_gen}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def room_state(viewer: Viewer, room: str, after: int = 0) -> dict:
    """GET /rooms/{room}/messages. With after=cursor only messages written
    since then; when scope_key changes the caller should refetch from 0."""
    engine = app_engine()
    scope = visible_scope(viewer.member_key, room, repo.get_day(engine))
    with engine.connect() as conn:
        cursor = _cursor(conn)    # read first: anything later has a higher rev
        gen = conn.execute(select(t.state.c.value).where(t.state.c.key == "reset_gen")).scalar()
        names = _names(conn)
        rows = _room_rows(conn, room, scope.day, after)
        lineages = _lineages(conn, [r["id"] for r in rows])
        pins = [_pin_view(r, names) for r, _ in _pin_rows(conn, room, scope)]
    return {"room": room, "day": scope.day, "scope_key": scope_key(scope, int(gen or 0)), "cursor": cursor,
            "messages": [_view(r, lineages.get(r["id"], set()), scope, names) for r in rows],
            "pins": pins}


def visible_messages(viewer: Viewer, room: str, day: int) -> list[dict]:
    scope = visible_scope(viewer.member_key, room, day)
    with app_engine().connect() as conn:
        names = _names(conn)
        rows = _room_rows(conn, room, day)
        lineages = _lineages(conn, [r["id"] for r in rows])
    return [_view(r, lineages.get(r["id"], set()), scope, names) for r in rows]


def _message_view(viewer: Viewer, message_id: int) -> dict:
    engine = app_engine()
    with engine.connect() as conn:
        row = _row(conn, message_id)
        scope = visible_scope(viewer.member_key, row["room"], repo.get_day(engine))
        return _view(row, _lineages(conn, [message_id]).get(message_id, set()), scope, _names(conn))


# ---------------------------------------------------------------------------
# Posting, limits and actions on a message
# ---------------------------------------------------------------------------

def _count_answer(conn, member_key: str) -> None:
    """Count one answer for today; raise LimitReached (rolling back) past a limit."""
    today, u = calendar_day(), t.usage.c
    maker = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    conn.execute(maker(t.usage).values(member_key=member_key, day=today, answers=1, web_calls=0)
                 .on_conflict_do_update(index_elements=["member_key", "day"],
                                        set_={"answers": t.usage.c.answers + 1}))
    mine = conn.execute(select(u.answers).where(u.member_key == member_key, u.day == today)).scalar()
    total = conn.execute(select(func.sum(u.answers)).where(u.day == today)).scalar()
    if mine > MEMBER_DAILY or total > TEAM_DAILY:
        raise LimitReached("That's the answer limit for today.")


def count_model_call() -> None:
    """Count one model call that isn't a chat answer (the break dashboard) as an
    answer by Co-X. It counts toward the team's daily total only; raises
    LimitReached (rolling back) past it."""
    today, u = calendar_day(), t.usage.c
    with _post_lock:
        with app_engine().begin() as conn:
            maker = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
            conn.execute(maker(t.usage).values(member_key=COX, day=today, answers=1, web_calls=0)
                         .on_conflict_do_update(index_elements=["member_key", "day"],
                                                set_={"answers": t.usage.c.answers + 1}))
            total = conn.execute(select(func.sum(u.answers)).where(u.day == today)).scalar()
            if total > TEAM_DAILY:
                raise LimitReached("That's the answer limit for today.")


def post_message(viewer: Viewer, room: str, text: str, payload: dict | None = None) -> dict:
    """Post a person's message. Co-X replies in a personal room always, in the
    team room only to "@Co-X". Raises PermissionError, LookupError, LimitReached.
    payload is stored as JSON on the person's message (a shared news card keeps
    its news_id there; the card itself is rebuilt for the room at view time)."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Write something first.")
    engine = app_engine()
    day = repo.get_day(engine)
    visible_scope(viewer.member_key, room, day)        # room check
    asks = room != TEAM_ROOM or bool(MENTION.search(text))
    reply_id = None
    with _post_lock:
        with engine.begin() as conn:
            if asks:
                _count_answer(conn, viewer.member_key)
            message_id = _insert_message(conn, room=room, author=viewer.member_key,
                                         kind="person", body=text, day=day,
                                         payload=json.dumps(payload) if payload else None)
            if asks:
                reply_id = _insert_message(
                    conn, room=room, author=COX, kind=COX, body=THINKING, status="pending",
                    day=day, asker=viewer.member_key, reply_to=message_id,
                    question=MENTION.sub("", text).strip() or text)
        if reply_id:
            chat_queue.submit(reply_id)
    return {"message": _message_view(viewer, message_id),
            "reply": _message_view(viewer, reply_id) if reply_id else None}


def post_system(room: str, text: str, day: int) -> int:
    """A one-line notice from the app (kind "system"), such as a story day change.
    It has no lineage and feeds no answer. Returns the message id."""
    with _post_lock:
        with app_engine().begin() as conn:
            return _insert_message(conn, room=room, author=repo.ADMIN_KEY, kind="system",
                                   body=text, day=day)


def _accessible(viewer: Viewer, message_id: int):
    """(row, the viewer's scope in its room, its lineage). Missing, deleted,
    someone else's personal room or after the story day all raise the same
    LookupError."""
    engine = app_engine()
    with engine.connect() as conn:
        row = _row(conn, message_id)
        lineage_ids = _lineages(conn, [message_id]).get(message_id, set())
    if row is None or row["status"] == "deleted":
        raise LookupError("Message not found.")
    try:
        scope = visible_scope(viewer.member_key, row["room"], repo.get_day(engine))
    except (PermissionError, LookupError):
        raise LookupError("Message not found.") from None
    if row["day"] > scope.day:
        raise LookupError("Message not found.")
    return row, scope, lineage_ids


def pin(viewer: Viewer, message_id: int, kind: str) -> dict:
    """Pin a visible, finished message as a decision, fact or open question.
    One pin per message; pinning again changes its kind."""
    if kind not in PIN_KINDS:
        raise ValueError(f"kind must be one of {PIN_KINDS}")
    row, scope, lineage_ids = _accessible(viewer, message_id)
    if row["status"] != "done" or row["kind"] == "system" or _hidden(lineage_ids, scope):
        raise Conflict("Only a finished message you can read can be pinned.")
    p = t.pins.c
    with app_engine().begin() as conn:
        _next_rev(conn)     # takes the write lock, so two pins at once can't both insert
        found = conn.execute(select(p.id, p.day).where(p.message_id == message_id)).first()
        if found:
            existing = found.id
            # A pin dated after today (the day moved back) is pinned again as of today.
            day = min(found.day or scope.day, scope.day)
            conn.execute(update(t.pins).where(p.id == existing)
                         .values(kind=kind, member_key=viewer.member_key, day=day))
        else:
            existing = conn.execute(t.pins.insert().values(
                message_id=message_id, room=row["room"], member_key=viewer.member_key,
                kind=kind, day=scope.day)).inserted_primary_key[0]
        names = _names(conn)
        pins = {r["id"]: r for r, _ in _pin_rows(conn, row["room"], scope)}
    if existing not in pins:     # deleted or hidden between the write and the read
        raise Conflict("That message changed while you were pinning it. Try again.")
    return _pin_view(pins[existing], names)


def share_to_team(viewer: Viewer, message_id: int) -> dict:
    """Post your own personal Co-X answer to the team room as your message."""
    row, scope, lineage_ids = _accessible(viewer, message_id)
    if (row["room"] != personal_room(viewer.member_key) or row["kind"] != COX
            or row["status"] != "done" or _hidden(lineage_ids, scope)):
        raise Conflict("Only a finished answer from your own personal room can be shared.")
    own = {c["id"] for c in repo.list_collections(app_engine()) if c["owner"] == viewer.member_key}
    with app_engine().begin() as conn:
        new_id = _insert_message(conn, room=TEAM_ROOM, author=viewer.member_key, kind="share",
                                 body=row["body"], day=scope.day, shared_from=message_id)
        _save_lineage(conn, new_id, lineage_ids - own, [message_id])
    return _message_view(viewer, new_id)


def delete_message(viewer: Viewer, message_id: int) -> None:
    """The author deletes their own; a room's owner anything in it; the asker
    their Co-X answer; the admin anything in the team room."""
    row, _, _ = _accessible(viewer, message_id)
    me = viewer.member_key
    if not (row["author"] == me or row["room"] == personal_room(me)
            or (row["kind"] == COX and row["asker"] == me)
            or (viewer.is_admin and row["room"] == TEAM_ROOM)):
        raise PermissionError("You can only delete your own messages.")
    with app_engine().begin() as conn:
        conn.execute(update(t.messages).where(t.messages.c.id == message_id).values(
            status="deleted", body="", payload=None, question=None, rev=_next_rev(conn)))
        conn.execute(delete(t.pins).where(t.pins.c.message_id == message_id))
        conn.execute(delete(t.message_collections)
                     .where(t.message_collections.c.message_id == message_id))


def retry(viewer: Viewer, message_id: int) -> dict:
    """Ask again for an error or discarded card, on today's story day."""
    row, scope, _ = _accessible(viewer, message_id)
    if row["kind"] != COX or row["status"] not in RETRYABLE or not row["question"]:
        raise Conflict("Only an error card can be retried.")
    m = t.messages.c
    with _post_lock:
        with app_engine().begin() as conn:
            _count_answer(conn, viewer.member_key)
            changed = conn.execute(update(t.messages)
                                   .where(m.id == message_id, m.status.in_(RETRYABLE))
                                   .values(status="pending", body=THINKING, payload=None,
                                           day=scope.day, asker=viewer.member_key,
                                           rev=_next_rev(conn))).rowcount
            if not changed:
                raise Conflict("Only an error card can be retried.")
        chat_queue.submit(message_id)
    return _message_view(viewer, message_id)


def recover_pending() -> int:
    """At startup: a reply still pending was cut off by a restart. Make it an error card."""
    with app_engine().begin() as conn:
        m = t.messages.c
        if conn.execute(select(func.count()).where(m.status == "pending")).scalar() == 0:
            return 0
        return conn.execute(update(t.messages).where(m.status == "pending").values(
            status="error", body=RESTART_TEXT, payload=None, rev=_next_rev(conn))).rowcount


# ---------------------------------------------------------------------------
# Answering (runs on the worker thread)
# ---------------------------------------------------------------------------

def _money(unit: str, value) -> str:
    if value is None:
        return "no data"
    return {"usd": f"${value:,.2f}", "percent": f"{value:.1f}%", "count": f"{value:,}",
            "stars": f"{value:.2f} stars"}.get(unit, str(value))


def _metric_evidence(question: str, day: int) -> list[dict]:
    """Headline numbers as evidence, cited like "Data: payout per order, days 3 to 13"."""
    items = []
    for m in pick_headline(question, day):
        values = ", ".join(_money(m["unit"], v) for v in m["values"])
        latest = _money(m["unit"], m["values"][-1])
        items.append({
            "chunk_id": f"data:{m['name']}", "source": "data", "label": m["cite"],
            "text": (f"{m['cite']}. Whole-company daily totals from the database: {values}. "
                     f"Baseline: {_money(m['unit'], m['baseline'])}. Day {day}: {latest}."),
            "graph_context": [],
            "line": (f"{m['label'][:1].upper()}{m['label'][1:]} on day {day}: {latest} "
                     f"(baseline {_money(m['unit'], m['baseline'])})."),
        })
    return items


def _not_covered(payload) -> bool:
    try:
        return json.loads(payload or "{}").get("covered") is False
    except (TypeError, ValueError, AttributeError):
        return False


def _uncovered_ids(conn, rows) -> set[int]:
    """Co-X answers that said "Nothing shared with this room covers that.", and
    shares of them. They add nothing beyond the metric evidence the next answer
    gets anyway, and they bias it toward saying the same again."""
    out = {r["id"] for r in rows if r["kind"] == COX and _not_covered(r["payload"])}
    sources = {r["shared_from"]: r["id"] for r in rows if r["kind"] == "share" and r["shared_from"]}
    if sources:
        m = t.messages.c
        for r in conn.execute(select(m.id, m.kind, m.payload).where(m.id.in_(list(sources)))):
            if r.kind == COX and _not_covered(r.payload):
                out.add(sources[r.id])
    return out


def _context(conn, job, scope: Scope, names: dict) -> tuple[dict, set[str], set[int]]:
    """The room's last 12 visible messages and newest 20 visible pins, as data
    with authors' names, plus the lineage and parent ids they bring. An
    uncovered Co-X answer (or a share of one) isn't given; its question is."""
    m = t.messages.c
    rows = conn.execute(select(t.messages).where(
        m.room == job["room"], m.day <= scope.day, m.status == "done", m.kind != "system",
        m.id < job["id"], m.id != (job["reply_to"] or 0)).order_by(m.id)).mappings().all()
    lineages = _lineages(conn, [r["id"] for r in rows])
    uncovered = _uncovered_ids(conn, rows)
    visible = [r for r in rows if not _hidden(lineages.get(r["id"], set()), scope)
               and r["id"] not in uncovered]
    recent = visible[-CONTEXT_MESSAGES:]
    pins = _pin_rows(conn, job["room"], scope)[:CONTEXT_PINS]

    collections, parent_ids = set(), set()
    for r in recent:
        if r["kind"] != "person":
            collections |= lineages.get(r["id"], set())
            parent_ids.add(r["id"])
    for p, pin_lineage in pins:
        collections |= pin_lineage
        parent_ids.add(p["message_id"])

    context = {
        "messages": [{"id": f"msg-{r['id']}", "author": names.get(r["author"], r["author"]),
                      "text": r["body"]} for r in recent],
        "pins": [{"id": f"pin-{p['id']}", "kind": p["kind"],
                  "author": names.get(p["author"], p["author"]), "text": p["body"]}
                 for p, _ in pins],
    }
    return context, collections, parent_ids


def _shared_since_last_answer(conn, job, scope: Scope) -> frozenset[str]:
    """Collections shared into this room since its previous finished Co-X
    answer, read from the level-change entries the level route logs with the
    room in their detail. Only ones the scope can read now count. Retrieval
    gives each a chance at a place in the evidence, once: the next answer
    after it starts from nothing new."""
    m, a = t.messages.c, t.activity.c
    previous = conn.execute(
        select(m.created_at).where(m.room == job["room"], m.kind == COX, m.status == "done",
                                   m.id < job["id"]).order_by(m.id.desc()).limit(1)).scalar()
    query = select(a.detail).where(a.action == "level_change")
    if previous is not None:
        query = query.where(a.created_at > previous)
    out = set()
    for row in conn.execute(query.order_by(a.id)):
        try:
            detail = json.loads(row.detail or "{}")
        except ValueError:
            continue
        if (isinstance(detail, dict) and detail.get("room") == job["room"]
                and detail.get("to") != "off" and detail.get("collection_id") in scope.collection_ids):
            out.add(detail["collection_id"])
    return frozenset(out)


def _compute(job, scope: Scope) -> dict:
    question = job["question"]
    engine = app_engine()
    with engine.connect() as conn:
        names = _names(conn)
        context, context_collections, parent_ids = _context(conn, job, scope, names)
        new_shares = _shared_since_last_answer(conn, job, scope)

    chunks = chat_search(question, scope, top_k=CHAT_TOP_K, prefer=new_shares)
    documents = build_evidence(chunks)
    owners = {}
    for item, chunk in zip(documents, chunks):
        metadata = chunk.get("metadata") or {}
        owners[item["chunk_id"]] = (metadata.get("collection_id"), metadata.get("owner"))
        item["author"] = metadata.get("author") or None
        item["shared_by"] = names.get(metadata.get("owner"))
    metrics = _metric_evidence(question, scope.day)
    evidence = documents + [{k: v for k, v in item.items() if k != "line"} for item in metrics]

    brief = get_provider().synthesize(question, evidence, context)

    by_id = {e["chunk_id"]: e for e in evidence}
    pins = {p["id"]: p for p in context["pins"]}
    cited = [c for c in brief.get("cited_chunk_ids", []) if c in by_id or c in pins]
    # For a why question, a cited metric alone doesn't count: it needs a document or pin.
    reasons = [c for c in cited if not c.startswith("data:")] if WHY.search(question) else cited
    covered = bool(brief.get("covered")) and bool(reasons) and bool((brief.get("answer") or "").strip())
    if covered:
        body = _plain(brief["answer"].strip())
    else:
        lines = [item["line"] for item in metrics]
        body = "\n".join(lines) + "\n\n" + NOTHING if lines else NOTHING

    counts: dict[str, int] = {}
    for collection_id, owner in owners.values():
        counts[owner] = counts.get(owner, 0) + 1
    payload = {
        "covered": covered,
        "key_points": [_plain(x) for x in brief.get("key_points", [])] if covered else [],
        "risks": [_plain(x) for x in brief.get("risks", [])] if covered else [],
        "action_items": [_plain(x) for x in brief.get("action_items", [])] if covered else [],
        "citations": [_citation(c, by_id, pins, owners, names) for c in cited] if covered else [],
        "context_used": {
            "sources": [{"owner": o, "name": names.get(o, o), "count": n} for o, n in sorted(counts.items())],
            "pins": len(context["pins"]), "messages": len(context["messages"]),
            "data": [item["label"] for item in metrics],
        },
    }
    lineage_ids = {cid for cid, _ in owners.values() if cid} | context_collections
    return {"body": body, "payload": payload, "lineage": lineage_ids, "parents": parent_ids}


def _citation(cid: str, by_id: dict, pins: dict, owners: dict, names: dict) -> dict:
    """A document names its owner. A metric ("Data: ...") or a pin has none."""
    if cid in pins:
        pin = pins[cid]
        return {"id": cid, "label": f"{PIN_LABEL.get(pin['kind'], 'Pin')}: {pin['author']}",
                "owner": None, "owner_name": None}
    owner = owners.get(cid, (None, None))[1]
    return {"id": cid, "label": by_id[cid]["label"], "owner": owner, "owner_name": names.get(owner)}


def _plain(text: str) -> str:
    """No em dashes in saved answers: a hyphen between numbers, a comma elsewhere."""
    text = re.sub(r"(?<=\d)\s*\u2014\s*(?=\d)", "-", text)
    return re.sub(r"\s*\u2014\s*", ", ", text)


def _run_with_timeout(fn, timeout: float):
    """Run fn on its own daemon thread. A hung call is abandoned, not killed;
    whatever it returns later is thrown away."""
    box = {}

    def target():
        try:
            box["value"] = fn()
        except Exception as error:   # handed back to the worker
            box["error"] = error

    thread = threading.Thread(target=target, name="cox-answer", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError
    if "error" in box:
        raise box["error"]
    return box["value"]


def _finish(message_id: int, status: str, body: str) -> None:
    """End a pending reply without an answer (error or discarded)."""
    m = t.messages.c
    with app_engine().begin() as conn:
        conn.execute(update(t.messages).where(m.id == message_id, m.status == "pending")
                     .values(status=status, body=body, payload=None, rev=_next_rev(conn)))


def _save(job, scope: Scope, result: dict) -> None:
    engine = app_engine()
    m = t.messages.c
    with engine.begin() as conn:
        rev = _next_rev(conn)                     # take the write lock before re-reading
        if conn.execute(select(m.status).where(m.id == job["id"])).scalar() != "pending":
            return                                # deleted or timed out meanwhile
        try:
            now = visible_scope_in(conn, job["asker"], job["room"])
        except (PermissionError, LookupError):
            now = None
        if now != scope:
            conn.execute(update(t.messages).where(m.id == job["id"]).values(
                status="discarded", body=DISCARDED_TEXT, payload=None, rev=rev))
            return
        conn.execute(update(t.messages).where(m.id == job["id"]).values(
            status="done", body=result["body"], payload=json.dumps(result["payload"]), rev=rev))
        _save_lineage(conn, job["id"], result["lineage"], result["parents"])
    repo.log_activity(engine, job["asker"], "ask", {
        "room": job["room"], "message_id": job["id"], "collections": sorted(result["lineage"])})


def run_answer(message_id: int) -> None:
    """Answer one pending reply. Called by the worker, one at a time."""
    engine = app_engine()
    with engine.connect() as conn:
        job = _row(conn, message_id)
    if job is None or job["status"] != "pending":
        return
    day = repo.get_day(engine)
    if day != job["day"]:
        _finish(message_id, "discarded", DISCARDED_TEXT)
        return
    try:
        scope = visible_scope(job["asker"], job["room"], day)
        result = _run_with_timeout(lambda: _compute(job, scope), answer_timeout())
    except Exception as error:
        # No question or evidence text in the log, only what went wrong.
        logger.warning("Co-X answer %s failed: %s", message_id, type(error).__name__)
        _finish(message_id, "error", ERROR_TEXT)
        return
    try:
        _save(job, scope, result)
    except Exception as error:
        logger.warning("Co-X answer %s didn't save: %s", message_id, type(error).__name__)
        fail_pending(message_id)


def fail_pending(message_id: int) -> None:
    """Best effort: turn a still-pending reply into an error card with Retry,
    so nothing is left saying "Co-X is thinking" forever."""
    try:
        _finish(message_id, "error", ERROR_TEXT)
    except Exception as error:
        logger.warning("Co-X answer %s stays pending: %s", message_id, type(error).__name__)
