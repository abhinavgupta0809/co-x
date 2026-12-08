from fastapi import APIRouter, Depends

from app.access.scope import Scope, request_scope
from app.api import knowledge

router = APIRouter()


@router.get("/graph")
def get_graph(scope: Scope = Depends(request_scope)):
    return {"indexed": knowledge.is_indexed(), **knowledge.graph_view(scope)}
