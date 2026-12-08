"""The competition view: each competitor's saved Google Play facts and saved news.

Android facts come from prebuilt/play.json (or COX_PLAY), saved by
tools/capture_play.py from the public Play page: rating, review count text and
the few reviews Google shows there. No percentages from a handful of reviews,
and no charts. A company missing from the file, or saved with a null rating,
shows android as null or with a null rating.
"""

import json
import os
from pathlib import Path

from app.metrics.series import REPO_ROOT
from app.news import store

COMPANIES = ("eBay", "Etsy", "Poshmark", "Depop", "ThredUp", "Mercari")
NEWS_FIELDS = ("id", "tag", "saved", "date", "headline", "publisher", "link", "summary")


def play_path() -> Path:
    return Path(os.getenv("COX_PLAY", str(REPO_ROOT / "prebuilt" / "play.json")))


def _load() -> dict:
    path = play_path()
    return json.loads(path.read_text()) if path.exists() else {}


def _android(saved: dict | None) -> dict | None:
    if not saved:
        return None
    return {"rating": saved.get("rating"), "review_count_text": saved.get("review_count_text"),
            "link": saved.get("link"), "fetched": saved.get("fetched"),
            "reviews": [{k: r.get(k) for k in ("stars", "date", "text")} for r in saved.get("reviews") or []]}


def competition() -> dict:
    data = _load()
    items = store.real_items()
    out = []
    for company in COMPANIES:
        news = sorted((i for i in items if i["company"] == company), key=lambda i: i["date"], reverse=True)
        out.append({"company": company,
                    "android": _android(data.get("companies", {}).get(company)),
                    "news": [{k: i.get(k) for k in NEWS_FIELDS} for i in news]})
    return {"source": data.get("source"), "fetched": data.get("fetched"), "companies": out}


rivals = competition
