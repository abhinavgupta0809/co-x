"""Chat routes for the team room and personal rooms.

GET  /rooms/{room}/messages?after=<cursor>  messages written since the cursor
     (all of them with after=0), every visible pin, the story day, a new
     cursor, and scope_key. When scope_key changes, a level or the day moved,
     so the caller should refetch from 0 to pick up hidden or restored text.
POST /rooms/{room}/messages {text}           post; Co-X replies (pending) when asked
POST /messages/{id}/pin {kind}               decision, fact or open
POST /messages/{id}/share                    your personal answer, to the team room
DELETE /messages/{id}
POST /messages/{id}/retry                    an error or discarded card
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.access.session import Viewer, current_viewer
from app.chat import service

router = APIRouter()


class PostBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PinBody(BaseModel):
    kind: Literal["decision", "fact", "open"]


def _room_errors(call):
    try:
        return call()
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except LookupError as error:
        raise HTTPException(404, str(error)) from None
    except service.LimitReached as error:
        raise HTTPException(429, str(error)) from None
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/rooms/{room}/messages")
def room_messages(room: str, after: int = Query(0, ge=0),
                  viewer: Viewer = Depends(current_viewer)):
    return _room_errors(lambda: service.room_state(viewer, room, after))


@router.post("/rooms/{room}/messages")
def post_message(room: str, body: PostBody, viewer: Viewer = Depends(current_viewer)):
    return _room_errors(lambda: service.post_message(viewer, room, body.text))


@router.post("/messages/{message_id}/pin")
def pin_message(message_id: int, body: PinBody, viewer: Viewer = Depends(current_viewer)):
    return {"pin": _room_errors(lambda: service.pin(viewer, message_id, body.kind))}


@router.post("/messages/{message_id}/share")
def share_message(message_id: int, viewer: Viewer = Depends(current_viewer)):
    return {"message": _room_errors(lambda: service.share_to_team(viewer, message_id))}


@router.delete("/messages/{message_id}")
def delete_message(message_id: int, viewer: Viewer = Depends(current_viewer)):
    _room_errors(lambda: service.delete_message(viewer, message_id))
    return {"ok": True}


@router.post("/messages/{message_id}/retry")
def retry_message(message_id: int, viewer: Viewer = Depends(current_viewer)):
    return {"message": _room_errors(lambda: service.retry(viewer, message_id))}
