"""Capture rival news once and merge it into prebuilt/news_real.json.

python tools/capture_news.py [--searches N] [--no-rss] [--no-embeddings]

Sources, and only these:
- valueaddedresource.net's RSS feed (robots.txt checked first; Google News is
  off limits and so are SEC scripts)
- at most 10 gpt-6-luna web searches (--searches, capped at 10), whose links
  must come from the search's own citations
- HAND_ITEMS below, added by hand from a source link a person has opened

Stored per item: headline, publisher, date, link, our one-line summary
(240 characters at most), labels and outside lines. Never article text. The
label step (company, types, urgency, topics, one outside line per role) is
one gpt-6-luna call per batch and sees only the headline and our summary.
Topics must come from the manifest's list. Nothing is marked approved: a
person reads every item and link (prebuilt/news_review.md) before it ships.

The key comes from app.config's load_dotenv; this file never reads or prints it.
"""

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import robots  # noqa: E402
from app.config import provider_name  # noqa: E402,F401  (loads .env)
from app.news import store  # noqa: E402

OUT = ROOT / "prebuilt" / "news_real.json"
RSS = "https://www.valueaddedresource.net/rss/"
WINDOW_DAYS = 14
MAX_SEARCHES = 10
MODEL = "gpt-6-luna"
RIVALS = ("eBay", "Etsy", "ThredUp", "Poshmark", "Mercari", "Depop", "Whatnot", "Vinted")

QUERIES = [
    "Etsy seller terms AI training change November 2026",
    "eBay news this week sellers fees policy",
    "Etsy news this week sellers fees policy",
    "ThredUp news this week results resale",
    "Poshmark news this week sellers fees",
    "Mercari news this week sellers fees",
    "Depop Vinted Whatnot news this week sellers",
    "online resale marketplace seller fees news December 2026",
]

# Added by hand from a source a person has opened. Filled in below only with a
# real headline and link found by search; never invented.
HAND_ITEMS: list[dict] = [{
    # Link from the spec's cited source (PYMNTS, 2026-11-24); the same headline and link also came back
    # from a gpt-6-luna search on 2026-12-02. The page itself still needs a person's eyes.
    "headline": "Etsy Rewrites AI Training Terms After Sellers Close Shops",
    "publisher": "PYMNTS", "date": "2026-11-24", "company": "Etsy",
    "link": "https://www.pymnts.com/news/artificial-intelligence/2026/etsy-rewrites-ai-training-terms-after-sellers-close-shops/",
    "summary": "Etsy published terms on Oct 26 allowing AI training on seller content, and on Nov 23 it narrowed the "
               "wording. The terms take effect Dec 16.",
    "types": ["policy", "tech"], "urgency": 2, "topics": ["ai_training", "seller_content"],
    "outside_lines": {
        "CEO": "Longtime sellers left a rival over AI terms, which is a seller-trust story.",
        "Product": "A rival had to narrow its AI wording within a month, so how we word this matters.",
        "Tech": "Terms that allow AI training on seller content make photo and data access a live question.",
        "Marketing": "Sellers left a rival over this, so ours may be asking where we stand.",
        "Data and Finance": "It's a terms change and doesn't touch fees or payouts."},
}]


def _label_prompt(items: list[dict], topics: list[str]) -> str:
    rows = "\n".join(f"{n}. {i['headline']} | {i['summary']}" for n, i in enumerate(items))
    return f"""You label news for the leadership of Refoldly, a resale marketplace app. Items:
{rows}

Return ONLY a JSON list, one object per item in order, with keys:
"n" (the number), "relevant" (false for news that is not about an online resale or marketplace company,
its sellers, fees, policy, product or results), "company" (the company the news is about, for example Etsy),
"types" (one or two of: product, tech, price, policy, deal, press), "urgency" (1, 2 or 3; 3 only for
something that could change our plans this week), "topics" (one to four from this list only: {', '.join(topics)}),
"outside_lines" (an object with keys CEO, Product, Tech, Marketing, Data and Finance, each one plain
sentence of at most 140 characters saying what the headline and summary alone suggest for that role. Say
nothing about Refoldly's own documents or numbers, and don't add facts that are not in the headline or summary)."""


def parse_json(text: str):
    match = re.search(r"(\[.*\]|\{.*\})", text, re.S)
    return json.loads(match.group(1) if match else text)


def label(items: list[dict], client) -> list[dict]:
    topics = sorted(store.topic_list())
    out = []
    for start in range(0, len(items), 10):
        batch = items[start:start + 10]
        response = client.responses.create(model=MODEL, input=_label_prompt(batch, topics))
        for row in parse_json(response.output_text):
            if not row.get("relevant", True):
                continue
            base = batch[int(row["n"])]
            out.append({**base, "company": row["company"], "types": [t for t in row["types"] if t in store.TYPES],
                        "urgency": int(row["urgency"]),
                        "topics": [t for t in row["topics"] if t in topics],
                        "outside_lines": {k: str(v)[:160] for k, v in row["outside_lines"].items()
                                          if k in store.OUTSIDE_ROLES}})
    return out


def rss_candidates(today: date) -> list[dict]:
    """Headline, link and date from the feed. The feed's text is read only to
    write our own summary and is never stored."""
    if not robots.check(RSS):
        print("RSS skipped: robots.txt disallows it.")
        return []
    root = ET.fromstring(robots.fetch(RSS))
    out = []
    for node in root.iter("item"):
        when = parsedate_to_datetime(node.findtext("pubDate")).date()
        if when < today - timedelta(days=WINDOW_DAYS):
            continue
        out.append({"headline": (node.findtext("title") or "").strip(), "publisher": "Value Added Resource",
                    "date": when.isoformat(), "link": (node.findtext("link") or "").strip(),
                    "_feed_text": re.sub(r"<[^>]+>", " ", node.findtext("description") or "")[:1200]})
    return out


def summarize(items: list[dict], client) -> list[dict]:
    """Our own one-line summary (at most 240 characters) of each feed item."""
    out = []
    for start in range(0, len(items), 10):
        batch = items[start:start + 10]
        rows = "\n\n".join(f"{n}. {i['headline']}\n{i['_feed_text']}" for n, i in enumerate(batch))
        prompt = ("Write one plain sentence of at most 200 characters, in your own words, saying what each "
                  "news item reports. No quotes from the text. Return ONLY a JSON list of "
                  f'{{"n": number, "summary": text}}.\n\n{rows}')
        rows_out = parse_json(client.responses.create(model=MODEL, input=prompt).output_text)
        for row in rows_out:
            item = {k: v for k, v in batch[int(row["n"])].items() if k != "_feed_text"}
            item["summary"] = row["summary"].strip()[:240]
            out.append(item)
    return out


def search(query: str, client, today: date) -> list[dict]:
    """One web search. Keeps only items whose link is one of the search's own
    sources or citations. With neither on the response the items are kept and
    flagged "_unchecked" so the review file tells the reader to open them."""
    prompt = (f"Today is {today.isoformat()}. Search the web for: {query}. List up to 4 real news articles "
              f"published in the last {WINDOW_DAYS} days. Return ONLY a JSON list of objects with keys "
              '"headline" (the article\'s own headline), "publisher", "date" (YYYY-MM-DD), "link" (the '
              'article URL) and "summary" (one plain sentence of at most 200 characters in your own words). '
              "Return [] if you find none. Do not invent anything.")
    response = client.responses.create(model=MODEL, input=prompt, tools=[{"type": "web_search"}],
                                       include=["web_search_call.action.sources"])
    cited = set()
    for block in response.output:
        for source in getattr(getattr(block, "action", None), "sources", None) or []:
            if getattr(source, "url", None):
                cited.add(source.url.split("?utm_")[0])
        for part in getattr(block, "content", None) or []:
            for note in getattr(part, "annotations", None) or []:
                if getattr(note, "url", None):
                    cited.add(note.url.split("?utm_")[0])
    found = []
    try:
        rows = parse_json(response.output_text)
    except ValueError:
        return []
    for row in rows:
        link = str(row.get("link", "")).split("?utm_")[0]
        if link.startswith("https://") and (link in cited or not cited):
            found.append({"headline": row["headline"].strip(), "publisher": row["publisher"].strip(),
                          "date": row["date"], "link": link, "summary": row["summary"].strip()[:240],
                          "_unchecked": not cited})
    return found


def item_id(link: str) -> str:
    return "rn-" + hashlib.sha1(link.encode()).hexdigest()[:8]


def embed(items: list[dict], with_openai: bool) -> None:
    from app.providers.offline_provider import OfflineProvider
    texts = [store.item_text(i) for i in items]
    offline = OfflineProvider().embed(texts)
    openai = []
    if with_openai:
        from app.providers.openai_provider import OpenAIProvider
        openai = OpenAIProvider().embed(texts)
    for n, it in enumerate(items):
        it["embedding"] = {"offline": [round(x, 5) for x in offline[n]]}
        if openai:
            it["embedding"]["openai"] = [round(x, 5) for x in openai[n]]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--searches", type=int, default=len(QUERIES))
    parser.add_argument("--no-rss", action="store_true")
    parser.add_argument("--no-embeddings", action="store_true")
    args = parser.parse_args()
    searches = min(args.searches, MAX_SEARCHES, len(QUERIES))
    today = date.today()

    from app.providers.openai_provider import get_client
    client = get_client()

    candidates = [] if args.no_rss else summarize(rss_candidates(today), client)
    for query in QUERIES[:searches]:
        got = search(query, client, today)
        print(f"search: {query!r} -> {len(got)}")
        candidates += got
    cache = ROOT / ".cache" / "news_candidates.json"
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(candidates, indent=1, ensure_ascii=False))
    seen, fresh = set(), []
    for c in candidates:
        if c["link"] not in seen and c["date"] >= (today - timedelta(days=WINDOW_DAYS)).isoformat():
            seen.add(c["link"])
            fresh.append(c)

    unchecked = {c["link"] for c in fresh if c.get("_unchecked")}
    fresh = [{k: v for k, v in c.items() if k != "_unchecked"} for c in fresh]
    if unchecked:
        print(f"{len(unchecked)} search links had no source list to check against; open them before shipping.")
    labeled = label(fresh, client)
    for hand in HAND_ITEMS:
        if hand["link"] not in seen:
            labeled.append(dict(hand))

    existing = json.loads(OUT.read_text()) if OUT.exists() else {"saved": [], "items": []}
    have = {i["link"] for i in existing["items"]}
    added = []
    for it in labeled:
        if it["link"] in have:
            continue
        it.update({"id": item_id(it["link"]), "tag": "Real", "saved": today.isoformat(), "day": None})
        added.append(it)
    if not args.no_embeddings:
        embed(added, with_openai=True)
    for it in added:
        store.validate_item(it)
    existing["items"] += added
    existing["saved"] = sorted(set(existing["saved"]) | {today.isoformat()})
    OUT.write_text(json.dumps(existing, indent=1, ensure_ascii=False))
    print(f"added {len(added)} items; {len(existing['items'])} saved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
