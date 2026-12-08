"""Who is asking. Viewer plus the FastAPI dependencies that need a session."""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from app.store import repo
from app.store.db import app_engine

COOKIE = "cox_session"


@dataclass(frozen=True)
class Viewer:
    member_key: str
    role: str
    is_admin: bool


def current_viewer(request: Request) -> Viewer:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Join with your code first.")
    engine = app_engine()
    row = repo.find_session(engine, repo.sha256_hex(token))
    if row is None:
        raise HTTPException(401, "Join with your code first.")
    if repo.session_expired(row):     # the cookie lasts 7 days; so does the server side
        repo.delete_session(engine, repo.sha256_hex(token))
        raise HTTPException(401, "Join with your code first.")
    if row["is_admin"]:
        return Viewer(member_key=repo.ADMIN_KEY, role="admin", is_admin=True)
    member = repo.get_member(engine, row["member_key"])
    if member is None:
        raise HTTPException(401, "Join with your code first.")
    return Viewer(member_key=member["key"], role=member["role"], is_admin=False)


def admin_only(viewer: Viewer = Depends(current_viewer)) -> Viewer:
    if not viewer.is_admin:
        raise HTTPException(403, "Admin only.")
    return viewer
