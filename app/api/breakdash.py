"""GET /data/break: the break dashboard for the signed-in viewer on the story day.

The first request on a day the alert is on starts Co-X's one build for that
break; see app.breakdash. Split queries reach tech and finance only.
"""

from fastapi import APIRouter, Depends

from app.access.session import Viewer, current_viewer
from app.breakdash import view
from app.store import repo
from app.store.db import app_engine

router = APIRouter(prefix="/data")


@router.get("/break")
def data_break(viewer: Viewer = Depends(current_viewer)):
    return view(viewer.role, repo.get_day(app_engine()))
