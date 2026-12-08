"""Join, leave, who am I, story day and reset."""

import hmac
import secrets
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.access.scope import TEAM_ROOM
from app.chat import service
from app.config import https_only
from app.access.session import COOKIE, Viewer, admin_only, current_viewer
from app.store import repo
from app.store.db import app_engine

router = APIRouter()

MAX_WRONG = 50     # per address per window; one shared room (or tunnel) mustn't lock everyone out
WINDOW_SECONDS = 600
_wrong: dict[str, list[float]] = defaultdict(list)


def clear_rate_limit() -> None:
    _wrong.clear()


def _recent_wrong(addr: str) -> list[float]:
    cutoff = time.monotonic() - WINDOW_SECONDS
    _wrong[addr] = [ts for ts in _wrong[addr] if ts > cutoff]
    return _wrong[addr]


class JoinBody(BaseModel):
    code: str = Field(max_length=200)


class DayBody(BaseModel):
    day: int = Field(ge=repo.FIRST_DAY, le=repo.LAST_DAY)


def _match(code: str) -> str | None:
    digest = repo.sha256_hex(code.strip())
    found = None
    for key, stored in repo.code_hashes().items():
        if hmac.compare_digest(digest, stored):
            found = key
    return found


@router.post("/join")
def join(body: JoinBody, request: Request, response: Response):
    addr = request.client.host if request.client else "unknown"
    wrong = _recent_wrong(addr)
    if len(wrong) >= MAX_WRONG:
        raise HTTPException(429, "Too many tries. Wait a few minutes.")
    key = _match(body.code)
    if key is None:
        wrong.append(time.monotonic())
        raise HTTPException(401, "That code didn't work.")

    token = secrets.token_urlsafe(32)
    repo.create_session(app_engine(), repo.sha256_hex(token), key, key == repo.ADMIN_KEY)
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="lax",
        secure=https_only(), max_age=7 * 24 * 3600, path="/")
    return {"ok": True}


@router.post("/leave")
def leave(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        repo.delete_session(app_engine(), repo.sha256_hex(token))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(viewer: Viewer = Depends(current_viewer)):
    engine = app_engine()
    day = repo.get_day(engine)
    if viewer.is_admin:
        return {"member_key": "admin", "name": "Admin", "title": "Admin",
                "role": "admin", "is_admin": True, "day": day}
    member = repo.get_member(engine, viewer.member_key)
    return {"member_key": member["key"], "name": member["name"], "title": member["title"],
            "role": member["role"], "is_admin": False, "day": day}


@router.post("/day")
def set_day(body: DayBody, viewer: Viewer = Depends(current_viewer)):
    engine = app_engine()
    repo.set_day(engine, body.day)
    name = "Admin" if viewer.is_admin else repo.get_member(engine, viewer.member_key)["name"]
    service.post_system(TEAM_ROOM, f"Story day set to Nov {body.day} by {name}", body.day)
    return {"day": body.day}


@router.post("/admin/reset")
def admin_reset(viewer: Viewer = Depends(admin_only)):
    repo.reset(app_engine())
    clear_rate_limit()
    return {"ok": True, "day": repo.DEFAULT_DAY}
