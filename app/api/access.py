"""The Access screen: my collections and their levels, what Co-X can read in
a room, and the activity log."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.access.scope import TEAM_ROOM, personal_room, scope_or_http_error
from app.access.session import Viewer, current_viewer
from app.store import repo
from app.store.db import app_engine

router = APIRouter()

ACTIVITY_LIMIT = 200
NOT_YOURS = "Only the owner can change this collection."


class LevelBody(BaseModel):
    level: Literal["off", "private", "team"]


def _collection_view(row: dict) -> dict:
    return {key: row[key] for key in ("id", "name", "owner", "level", "starting_level")}


@router.get("/collections")
def my_collections(viewer: Viewer = Depends(current_viewer)):
    rows = repo.list_collections(app_engine())
    return {"collections": [_collection_view(r) for r in rows if r["owner"] == viewer.member_key]}


@router.put("/collections/{collection_id}/level")
def set_level(collection_id: str, body: LevelBody, viewer: Viewer = Depends(current_viewer)):
    engine = app_engine()
    collection = repo.get_collection(engine, collection_id)

    # Missing and not-yours get the same 403, so ids of others' collections don't leak.
    if collection is None or viewer.is_admin or collection["owner"] != viewer.member_key:
        raise HTTPException(403, NOT_YOURS)

    old = collection["level"]
    if body.level != old:
        repo.set_level(engine, collection_id, body.level)
        # The team hears about a change that shares or un-shares; anything
        # else stays in the owner's personal log.
        room = TEAM_ROOM if "team" in (old, body.level) else personal_room(viewer.member_key)
        repo.log_activity(engine, viewer.member_key, "level_change", {
            "room": room, "collection_id": collection_id, "name": collection["name"],
            "from": old, "to": body.level,
        })

    return {"id": collection_id, "level": body.level}


@router.get("/access/{room}")
def what_co_x_can_read(room: str, viewer: Viewer = Depends(current_viewer)):
    scope = scope_or_http_error(viewer, room)
    rows = repo.list_collections(app_engine())
    return {
        "room": room,
        "day": scope.day,
        "collections": [_collection_view(r) for r in rows if r["id"] in scope.collection_ids],
    }


@router.get("/activity")
def activity(viewer: Viewer = Depends(current_viewer)):
    readable = {TEAM_ROOM} if viewer.is_admin else {TEAM_ROOM, personal_room(viewer.member_key)}
    entries = [e for e in repo.list_activity(app_engine()) if e["detail"].get("room") in readable]
    return {"activity": [
        {"id": e["id"], "member_key": e["member_key"], "action": e["action"],
         "detail": e["detail"], "created_at": repo.iso_utc(e["created_at"])}
        for e in entries[:ACTIVITY_LIMIT]
    ]}
