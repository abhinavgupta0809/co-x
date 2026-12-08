"""What a request may read. visible_scope is the only place that decides.

Levels: "off" is stored and never read. "private" is read only by its owner,
and only in the owner's personal room. "team" is read by everyone in every
room. Anything else is treated as off.

Rooms: "team", or "personal:<member key>". The admin has no personal room.
"""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Query
from sqlalchemy import select

from app.access.session import Viewer, current_viewer
from app.store import repo, schema
from app.store.db import app_engine

TEAM_ROOM = "team"
PERSONAL_PREFIX = "personal:"


@dataclass(frozen=True)
class Scope:
    collection_ids: frozenset[str]
    day: int


def personal_room(member_key: str) -> str:
    return f"{PERSONAL_PREFIX}{member_key}"


def default_room(viewer: Viewer) -> str:
    return TEAM_ROOM if viewer.is_admin else personal_room(viewer.member_key)


def _check_room(member_key: str, room: str) -> None:
    if room == TEAM_ROOM:
        return
    if not room.startswith(PERSONAL_PREFIX):
        raise LookupError(f"Room not found: {room}")
    if member_key == repo.ADMIN_KEY or room != personal_room(member_key):
        raise PermissionError("That's someone else's room.")


def _visible(collection: dict, member_key: str, room: str) -> bool:
    if collection["level"] == "team":
        return True
    return (collection["level"] == "private"
            and collection["owner"] == member_key
            and room == personal_room(member_key))


def visible_scope(member_key: str, room: str, day: int) -> Scope:
    """Collections `member_key` may read in `room`, and the story-day limit.

    Raises PermissionError for another member's personal room and
    LookupError for a room that doesn't exist.
    """
    _check_room(member_key, room)
    collections = repo.list_collections(app_engine())
    return Scope(
        collection_ids=frozenset(c["id"] for c in collections if _visible(c, member_key, room)),
        day=day,
    )


def visible_scope_in(conn, member_key: str, room: str) -> Scope:
    """visible_scope read inside the caller's transaction, with the story day
    taken from the database. Used to re-check just before saving an answer.

    The rows are read FOR SHARE, so on Postgres a level or day change waits
    for the caller's commit. SQLite has no row locks; there the caller takes
    the write lock first (any write), which blocks every other writer.
    """
    _check_room(member_key, room)
    day = conn.execute(select(schema.state.c.value).where(schema.state.c.key == "day")
                       .with_for_update(read=True)).scalar()
    rows = conn.execute(select(schema.collections).with_for_update(read=True)).mappings().all()
    return Scope(
        collection_ids=frozenset(c["id"] for c in rows if _visible(c, member_key, room)),
        day=int(day) if day is not None else repo.DEFAULT_DAY,
    )


def resolve_room(viewer: Viewer, room: str | None) -> str:
    return room or default_room(viewer)


def scope_or_http_error(viewer: Viewer, room: str) -> Scope:
    try:
        return visible_scope(viewer.member_key, room, repo.get_day(app_engine()))
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except LookupError as error:
        raise HTTPException(404, str(error)) from None


def request_scope(
    room: str | None = Query(None, description="team or personal:<member>; default your personal room"),
    viewer: Viewer = Depends(current_viewer),
) -> Scope:
    """FastAPI dependency: the signed-in viewer's scope for ?room= on today's story day."""
    return scope_or_http_error(viewer, resolve_room(viewer, room))
