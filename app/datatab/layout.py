"""Each member's Data tab layout: an ordered list of {query_id, chart, hidden}.

Stored as JSON in the `state` table under data_layout:<member>. No row means
the role's default. Admin reset deletes every row, so defaults come back.

A saved query isn't offered before its available_from story day. Its widget
stays in the stored layout but is left out of what's shown on an earlier day,
and comes back when the day reaches it. Saving on an earlier day keeps those
widgets, so moving the day back and forth never loses them.
"""

import json

from app.datatab.catalog import can_see_splits, default_queries, query_by_id
from app.store import repo
from app.store.db import app_engine

CHARTS = ("line", "bar", "table")
MAX_WIDGETS = 30


class LayoutError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _key(member_key: str) -> str:
    return repo.DATA_LAYOUT_PREFIX + member_key


def default_layout(role: str, day: int | None = None) -> list[dict]:
    """The role's default widgets; on `day`, only those available then."""
    return [{"query_id": i, "chart": query_by_id(i).chart_hint, "hidden": False}
            for i in default_queries(role, day)]


def _allowed(role: str, widget: dict) -> bool:
    q = query_by_id(widget.get("query_id"))
    return q is not None and (can_see_splits(role) or not q.split) \
        and widget.get("chart") in CHARTS


def _available(widget: dict, day: int) -> bool:
    return query_by_id(widget["query_id"]).available(day)


def _stored(role: str, member_key: str) -> list[dict] | None:
    """Every stored widget the role may see, on any day. None with no row."""
    value = repo.get_state(app_engine(), _key(member_key))
    if value is None:
        return None
    return [{"query_id": w["query_id"], "chart": w["chart"], "hidden": bool(w.get("hidden"))}
            for w in json.loads(value) if isinstance(w, dict) and _allowed(role, w)]


def get_layout(role: str, member_key: str, day: int) -> dict:
    """{"widgets": [...], "is_default": bool} on story day `day`. Anything stored
    that the role can't see, that no longer exists, or that isn't available
    yet is left out on the way out (and kept in storage)."""
    stored = _stored(role, member_key)
    if stored is None:
        return {"widgets": default_layout(role, day), "is_default": True}
    return {"widgets": [w for w in stored if _available(w, day)], "is_default": False}


def save_layout(role: str, member_key: str, widgets: list[dict], day: int) -> dict:
    """Check and store. LayoutError(400) for an unknown or repeated query,
    LayoutError(403) for a split query the role can't see. A widget for a query
    that isn't available on `day` is kept but not shown. Widgets the person had
    (or would have by default) that aren't available on `day` stay stored."""
    seen = set()
    for w in widgets:
        q = query_by_id(w["query_id"])
        if q is None:
            raise LayoutError(400, f"There's no saved query called {w['query_id']!r}.")
        if q.split and not can_see_splits(role):
            raise LayoutError(403, "Breakdowns are for Tech and Data only.")
        if w["chart"] not in CHARTS:
            raise LayoutError(400, f"A chart is one of {', '.join(CHARTS)}.")
        if q.id in seen:
            raise LayoutError(400, f"{q.id} is in the layout twice.")
        seen.add(q.id)
    if len(widgets) > MAX_WIDGETS:
        raise LayoutError(400, f"A layout holds up to {MAX_WIDGETS} charts.")
    clean = [{"query_id": w["query_id"], "chart": w["chart"], "hidden": bool(w["hidden"])}
             for w in widgets]
    before = _stored(role, member_key)
    if before is None:
        before = default_layout(role)
    later = [w for w in before if not _available(w, day) and w["query_id"] not in seen]
    stored = (clean + later)[:MAX_WIDGETS]
    repo.put_state(app_engine(), _key(member_key), json.dumps(stored))
    return {"widgets": [w for w in stored if _available(w, day)], "is_default": False}
