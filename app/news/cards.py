"""News cards, built by code at view time. No model call.

Full: headline, outside line, inside half and Share. Brief: headline and link.
"""

from datetime import date

from app.access.scope import TEAM_ROOM
from app.news import store
from app.news.join import inside_from_chunks, scope_chunks
from app.news.routing import FULL, route

NOTHING_INTERNAL = "Nothing internal on this yet"
OUTSIDE_KEY = {"ceo": "CEO", "product": "Product", "tech": "Tech", "marketing": "Marketing",
               "finance": "Data and Finance"}
SHARED_PREFIX = "Shared news: "


def _short(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.strftime('%b')} {d.day}"


def label(it: dict) -> str:
    return f"Real, saved {_short(it['saved'])}" if it["tag"] == "Real" and it.get("saved") \
        else ("Real" if it["tag"] == "Real" else "Simulated")


def _base(it: dict) -> dict:
    return {"id": it["id"], "tag": it["tag"], "label": label(it), "saved": it.get("saved"),
            "date": it["date"], "day": it.get("day"), "company": it["company"],
            "headline": it["headline"], "publisher": it["publisher"], "link": it["link"],
            "summary": it["summary"], "types": it["types"], "urgency": it["urgency"]}


def cards(viewer, room: str, day: int) -> list[dict]:
    """The news cards this viewer gets in `room` on story day `day`, newest first.
    The admin has no role and gets none."""
    if viewer.is_admin:
        return []
    visible = [(it, route(it, viewer.role)) for it in store.all_items() if store.on_day(it, day)]
    visible = [(it, level) for it, level in visible if level]
    chunks = scope_chunks(viewer.member_key, room, day) if any(l == FULL for _, l in visible) else []
    out = []
    for it, level in visible:
        card = {**_base(it), "level": level}
        if level == FULL:
            inside = inside_from_chunks(it, viewer.member_key, chunks)
            card["outside_line"] = it["outside_lines"].get(OUTSIDE_KEY[viewer.role])
            card["inside"] = inside
            # What the join already knows, so Home can rank by relevance to this viewer.
            card["first_own"] = bool(inside and inside[0].get("own"))
            card["best_score"] = max((i.get("score") or 0 for i in inside), default=0)
            if not inside:
                card["nothing_internal"] = NOTHING_INTERNAL
            card["can_share"] = True
        out.append(card)
    out.sort(key=lambda c: (c["date"], c["urgency"], c["id"]), reverse=True)
    return out


def shared_card(item_id: str, day: int) -> dict | None:
    """The card as a team-room message shows it: the item and link, plus an inside
    half worked out again for the team room, with no outside line and no "own"."""
    it = store.get_item(item_id)
    if it is None or not store.on_day(it, day):
        return None
    inside = inside_from_chunks(it, None, scope_chunks(None, TEAM_ROOM, day))
    card = {**_base(it), "level": "shared", "inside": inside}
    if not inside:
        card["nothing_internal"] = NOTHING_INTERNAL
    return card


def share_text(it: dict) -> str:
    return f"{SHARED_PREFIX}{it['headline']}\n{it['link']}"
