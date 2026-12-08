"""Capture each competitor's public Google Play page once: rating, review count, featured reviews.

python tools/capture_play.py

Public pages only. For every app this reads robots.txt first and refuses any
URL it disallows (Play's robots.txt blocks /store/getreviews, /store/search
and /_, and none of those is ever requested). It then fetches the public
details page, one request per app, with the generic User-Agent from
tools/robots.py, no cookies and nothing personal, pausing between apps.

Saved to prebuilt/play.json per company: package, link, fetched, rating,
review_count_text and up to three of the reviews Google shows on that page
(stars, date, text cut at 240 characters). Reviewer names and avatars are
never saved. Nothing is marked approved: a person reads prebuilt/news_review.md.

The page's class names can change. The parser is defensive and fails closed:
anything it can't read confidently becomes null, and a page whose title
doesn't match the company saves nulls rather than a guess.
"""

import html as htmllib
import json
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import robots  # noqa: E402

OUT = ROOT / "prebuilt" / "play.json"
ROBOTS_URL = "https://play.google.com/robots.txt"
PAUSE_SECONDS = 3
MAX_REVIEWS = 3
MAX_TEXT = 240

# Package ids confirmed on 2026-12-02 by fetching each details page and checking its title.
COMPETITORS = {
    "eBay": {"package": "com.ebay.mobile", "title": "ebay"},
    "Etsy": {"package": "com.etsy.android", "title": "etsy"},
    "Poshmark": {"package": "com.poshmark.app", "title": "poshmark"},
    "Depop": {"package": "com.depop", "title": "depop"},
    "ThredUp": {"package": "com.thredup.android", "title": "thredup"},
    "Mercari": {"package": "com.mercariapp.mercari", "title": "mercari"},
}


def details_url(package: str) -> str:
    return f"https://play.google.com/store/apps/details?id={package}&hl=en_US&gl=US"


def _text(fragment: str) -> str:
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _cap(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1].rstrip() + "…"


def _iso(day: str) -> str | None:
    try:
        return datetime.strptime(day.strip(), "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


def _own_stars(page: str, date_at: int) -> list[str]:
    """Star labels between the previous review's date and this one's, so a review never borrows a neighbor's."""
    floor = page.rfind('class="bp9Aid">', 0, date_at)
    return re.findall(r'aria-label="Rated ([1-5]) stars? out of five stars"', page[max(floor, 0):date_at])


def parse(page: str, name_hint: str) -> dict:
    """Return {rating, review_count_text, reviews}; nulls and [] for anything not read confidently."""
    empty = {"rating": None, "review_count_text": None, "reviews": []}
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S)
    if not title or name_hint.lower() not in _text(title.group(1)).lower():
        return empty
    block = re.search(r'itemprop="starRating".{0,600}?aria-label="Rated ([0-5](?:\.\d)?) stars? out of five stars"'
                      r'.{0,600}?class="g1rdde">\s*([\d.,]+\s?[KMB]?) reviews?\s*<', page, re.S)
    if not block:
        return empty
    rating, count = float(block.group(1)), block.group(2).replace(" ", "")
    reviews = []
    for m in re.finditer(r'class="bp9Aid">([^<]+)</span>', page):
        if len(reviews) >= MAX_REVIEWS:
            break
        stars = _own_stars(page, m.start())
        body = re.match(r'\s*</div>\s*</header>\s*<div class="h3YV2d">(.*?)</div>', page[m.end():m.end() + 6000], re.S)
        text = _text(body.group(1)) if body else ""
        when = _iso(m.group(1))
        if not stars or not text or not when:
            continue
        reviews.append({"stars": int(stars[-1]), "date": when, "text": _cap(text)})
    return {"rating": rating, "review_count_text": count + " reviews", "reviews": reviews}


def capture(fetch=robots.fetch, pause=time.sleep, today: str | None = None) -> dict:
    """One robots.txt read, then one page fetch per app. A failed robots.txt read raises (fail closed)."""
    robots_text = fetch(ROBOTS_URL)
    stamp = today or date.today().isoformat()
    companies = {}
    for index, (company, spec) in enumerate(COMPETITORS.items()):
        url = details_url(spec["package"])
        entry = {"package": spec["package"], "link": url, "fetched": stamp,
                 "rating": None, "review_count_text": None, "reviews": []}
        if not robots.allowed(url, robots_text):
            entry["note"] = "robots.txt disallows this page, so nothing was fetched"
        else:
            if index:
                pause(PAUSE_SECONDS)
            try:
                parsed = parse(fetch(url), spec["title"])
            except Exception as err:  # network or HTTP failure: save nulls, say why
                parsed = {}
                entry["note"] = f"fetch failed: {type(err).__name__}"
            entry.update(parsed)
            if "note" not in entry and parsed.get("rating") is None:
                entry["note"] = "the page couldn't be parsed, so nothing was saved"
        companies[company] = entry
    return {"source": "Google Play public app pages (Android, US, English)", "fetched": stamp,
            "companies": companies}


def main() -> int:
    data = capture()
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    for company, e in data["companies"].items():
        print(f"{company}: {e['rating']} {e['review_count_text']} {len(e['reviews'])} reviews {e.get('note', '')}")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
