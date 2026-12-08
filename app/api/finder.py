"""POST /finder {text}: past work with outcomes for the draft in front of the viewer."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.access.session import Viewer, current_viewer
from app.finder import service
from app.store import repo
from app.store.db import app_engine

router = APIRouter()


class FinderRequest(BaseModel):
    text: str = Field(default="", max_length=20_000)


@router.post("/finder")
def finder(body: FinderRequest, viewer: Viewer = Depends(current_viewer)):
    if viewer.is_admin:
        raise HTTPException(403, "The admin has no personal room. Join as a member to use the finder.")
    day = repo.get_day(app_engine())
    seen = service.load_seen(viewer.member_key)
    if seen is None:     # first call: what's there now is the baseline, not New
        seen = service.baseline_ids(viewer, day)
        service.save_seen(viewer.member_key, seen)
    results = service.find_past_work(viewer, body.text, day, seen)
    if results:
        service.save_seen(viewer.member_key, seen | {r["id"] for r in results})
    return {"day": day, "results": results}
