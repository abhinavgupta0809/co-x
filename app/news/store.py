"""Saved news items: simulated press about Refoldly and real, hand-checked rival news.

Only headline, publisher, date, link, our own one-line summary, labels and the
outside lines are stored, never article text. validate_item enforces that for
the capture tool and the tests.

Simulated items (demo_data/refoldly/news_simulated.json) follow the story day.
Real items (prebuilt/news_real.json, or COX_NEWS_REAL) ignore it.
"""

import functools
import json
import os
from pathlib import Path

from app.metrics.series import REPO_ROOT

TYPES = ("product", "tech", "price", "policy", "deal", "press")
OUTSIDE_ROLES = ("CEO", "Product", "Tech", "Marketing", "Data and Finance")
SUMMARY_MAX = 240
ALLOWED_KEYS = frozenset({
    "id", "tag", "saved", "date", "day", "company", "headline", "publisher", "link", "summary",
    "types", "urgency", "topics", "outside_lines", "embedding", "timestamp", "synthetic"})
REQUIRED_KEYS = ("id", "tag", "date", "company", "headline", "publisher", "link", "summary",
                 "types", "urgency", "topics", "outside_lines")


def _demo_dir() -> Path:
    return Path(os.getenv("COX_DEMO_DATA", str(REPO_ROOT / "demo_data" / "refoldly")))


def real_path() -> Path:
    return Path(os.getenv("COX_NEWS_REAL", str(REPO_ROOT / "prebuilt" / "news_real.json")))


def topic_list() -> frozenset[str]:
    """The fixed topic list: every topic the manifest uses."""
    manifest = json.loads((_demo_dir() / "manifest.json").read_text())
    return frozenset(t for i in manifest["items"] for t in i.get("topics", []))


def validate_item(it: dict) -> None:
    """Raise ValueError if an item holds anything but the allowed fields."""
    extra = set(it) - ALLOWED_KEYS
    if extra:
        raise ValueError(f"{it.get('id')}: unexpected keys {sorted(extra)} (no article text)")
    missing = [k for k in REQUIRED_KEYS if k not in it]
    if missing:
        raise ValueError(f"{it.get('id')}: missing {missing}")
    if it["tag"] not in ("Real", "Simulated"):
        raise ValueError(f"{it['id']}: tag must be Real or Simulated")
    if len(it["summary"]) > SUMMARY_MAX:
        raise ValueError(f"{it['id']}: summary is over {SUMMARY_MAX} characters")
    if it["tag"] == "Real" and not str(it["link"]).startswith("https://"):
        raise ValueError(f"{it['id']}: a real item needs an https:// link")
    if not it["types"] or not set(it["types"]) <= set(TYPES):
        raise ValueError(f"{it['id']}: types must come from {TYPES}")
    if it["urgency"] not in (1, 2, 3):
        raise ValueError(f"{it['id']}: urgency must be 1, 2 or 3")
    if not set(it["topics"]) <= topic_list():
        raise ValueError(f"{it['id']}: topics outside the manifest's list")
    if set(it["outside_lines"]) - set(OUTSIDE_ROLES):
        raise ValueError(f"{it['id']}: unknown outside-line role")


def simulated_items() -> list[dict]:
    data = json.loads((_demo_dir() / "news_simulated.json").read_text())
    return [{**i, "saved": None} for i in data["items"]]


def real_items() -> list[dict]:
    path = real_path()
    if not path.exists():
        return []
    return [{**i, "saved": i.get("saved"), "day": None} for i in json.loads(path.read_text())["items"]]


def all_items() -> list[dict]:
    return simulated_items() + real_items()


def get_item(item_id: str) -> dict | None:
    return next((i for i in all_items() if i["id"] == item_id), None)


def on_day(it: dict, day: int) -> bool:
    """Simulated items exist from their story day. Real items ignore the day."""
    return it["tag"] == "Real" or it["day"] <= day


def item_text(it: dict) -> str:
    return f"{it['headline']}. {it['summary']}"


@functools.lru_cache(maxsize=512)
def _offline_vector(text: str) -> tuple[float, ...]:
    from app.providers.offline_provider import OfflineProvider
    return tuple(OfflineProvider().embed([text])[0])


def offline_vector(text: str) -> list[float]:
    return list(_offline_vector(text))


def item_vector(it: dict, provider: str) -> list[float] | None:
    """The item's stored embedding for `provider`, or None when it has none."""
    stored = it.get("embedding") or {}
    return stored.get(provider) if isinstance(stored, dict) else None
