"""GET /competition (and its older name /rivals): Android Play facts and saved news per competitor."""

from fastapi import APIRouter, Depends

from app.access.session import Viewer, current_viewer
from app.news.rivals import competition

router = APIRouter()


@router.get("/competition")
@router.get("/rivals")
def competition_view(viewer: Viewer = Depends(current_viewer)):
    return competition()
