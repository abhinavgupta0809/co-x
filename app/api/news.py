"""GET /news and POST /news/{id}/share.

GET  /news?room=   the signed-in member's cards in that room (default: their
                   personal room), on today's story day. The admin has none.
POST /news/{id}/share   post the card to the team room as the sharer.
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.access.scope import resolve_room, scope_or_http_error
from app.access.session import Viewer, current_viewer
from app.chat import service
from app.news import cards, share

router = APIRouter()

ADMIN_HAS_NONE = "The admin has no news cards. Join as a member to see them."


def _member(viewer: Viewer) -> Viewer:
    if viewer.is_admin:
        raise HTTPException(403, ADMIN_HAS_NONE)
    return viewer


@router.get("/news")
def my_news(room: str | None = Query(None, description="team or personal:<member>"),
            viewer: Viewer = Depends(current_viewer)):
    _member(viewer)
    room = resolve_room(viewer, room)
    scope = scope_or_http_error(viewer, room)
    return {"room": room, "day": scope.day, "cards": cards(viewer, room, scope.day)}


@router.post("/news/{item_id}/share")
def share_news(item_id: str, viewer: Viewer = Depends(current_viewer)):
    _member(viewer)
    try:
        return {"message": share.share(viewer, item_id)}
    except LookupError as error:
        raise HTTPException(404, str(error)) from None
    except service.LimitReached as error:
        raise HTTPException(429, str(error)) from None
