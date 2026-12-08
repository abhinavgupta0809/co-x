from fastapi import APIRouter, Depends

from app.access.scope import Scope, request_scope
from app.access.session import Viewer, current_viewer
from app.api import knowledge

router = APIRouter()


@router.get("/status")
def get_status(viewer: Viewer = Depends(current_viewer), scope: Scope = Depends(request_scope)):
    # request_scope checks ?room= (403 for someone else's room). Status reads
    # no content, and only the admin sees the ingest counts.
    return {
        "status": "healthy",
        **knowledge.provider_info(),
        "indexed": knowledge.is_indexed(),
        "last_ingest": knowledge.last_ingest(full=viewer.is_admin),
    }
