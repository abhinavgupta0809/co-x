"""The Data tab: catalog, saved queries on the story day, and each member's layout.

Split items (breakdowns) are only for roles tech and finance. The admin may
read the catalog and run headline queries, and has no layout. No model call.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.access.session import Viewer, current_viewer
from app.datatab.catalog import can_see_splits, catalog, query_by_id, run_saved
from app.datatab.layout import MAX_WIDGETS, LayoutError, get_layout, save_layout
from app.datatab.runner import QueryError
from app.store import repo
from app.store.db import app_engine

router = APIRouter(prefix="/data")

SPLIT_ONLY = "Breakdowns are for Tech and Data only."
ADMIN_HAS_NONE = "The admin has no Data layout. Join as a member to have one."
NOT_YET = "That saved query isn't available on this story day yet."


class WidgetBody(BaseModel):
    query_id: str = Field(max_length=80)
    chart: Literal["line", "bar", "table"]
    hidden: bool = False


class LayoutBody(BaseModel):
    widgets: list[WidgetBody] = Field(max_length=MAX_WIDGETS)


def _day() -> int:
    return repo.get_day(app_engine())


@router.get("/catalog")
def data_catalog(viewer: Viewer = Depends(current_viewer)):
    return catalog(viewer.role, _day())


@router.get("/query/{query_id}")
def data_query(query_id: str, viewer: Viewer = Depends(current_viewer)):
    query = query_by_id(query_id)
    if query is None:
        raise HTTPException(404, "There's no saved query with that id.")
    if query.split and not can_see_splits(viewer.role):
        raise HTTPException(403, SPLIT_ONLY)
    day = _day()
    if not query.available(day):
        raise HTTPException(404, NOT_YET)
    try:
        return run_saved(query, day)
    except QueryError as error:
        raise HTTPException(500, f"The saved query didn't run: {error}") from None


@router.get("/layout")
def data_layout(viewer: Viewer = Depends(current_viewer)):
    if viewer.is_admin:
        raise HTTPException(403, ADMIN_HAS_NONE)
    return get_layout(viewer.role, viewer.member_key, _day())


@router.put("/layout")
def put_data_layout(body: LayoutBody, viewer: Viewer = Depends(current_viewer)):
    if viewer.is_admin:
        raise HTTPException(403, ADMIN_HAS_NONE)
    try:
        return save_layout(viewer.role, viewer.member_key,
                           [w.model_dump() for w in body.widgets], _day())
    except LayoutError as error:
        raise HTTPException(error.status, str(error)) from None
