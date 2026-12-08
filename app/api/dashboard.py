"""GET /dashboard: the signed-in member's role dashboard on today's story day."""

from fastapi import APIRouter, Depends, HTTPException

from app.access.session import Viewer, current_viewer
from app.dashboards.widgets import dashboard
from app.store import repo
from app.store.db import app_engine

router = APIRouter()

ADMIN_HAS_NONE = "The admin has no dashboard. Join as a member to see one."


@router.get("/dashboard")
def my_dashboard(viewer: Viewer = Depends(current_viewer)):
    if viewer.is_admin:
        raise HTTPException(403, ADMIN_HAS_NONE)
    try:
        return dashboard(viewer.role, viewer.member_key, repo.get_day(app_engine()))
    except ValueError as error:
        raise HTTPException(404, str(error)) from None
