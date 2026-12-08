"""Share a news card to the team room as a message from the sharer."""

from app.access.scope import TEAM_ROOM
from app.chat import service
from app.news import store
from app.news.cards import share_text
from app.news.routing import route
from app.store import repo
from app.store.db import app_engine

NOT_FOUND = "News item not found."


def share(viewer, item_id: str) -> dict:
    """Post the item and its link to the team room. Raises LookupError when the
    viewer doesn't get that card today (including the admin, who has no role)."""
    it = store.get_item(item_id)
    day = repo.get_day(app_engine())
    if it is None or viewer.is_admin or not store.on_day(it, day) or route(it, viewer.role) != "full":
        raise LookupError(NOT_FOUND)
    return service.post_message(viewer, TEAM_ROOM, share_text(it), payload={"news_id": it["id"]})["message"]
