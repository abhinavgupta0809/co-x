"""Would save Apple's public customer-review counts for eBay, Etsy and ThredUp. It doesn't.

python tools/capture_reviews.py

As of 2026-12-02 itunes.apple.com/robots.txt has "Disallow: /*/rss/*" for every
agent, which covers the reviews feed, so this tool refuses to run: it makes no
network call and writes nothing (prebuilt/reviews.json is not written). The
fetch code was removed on purpose.
"""


def main() -> int:
    print("Refused: itunes.apple.com/robots.txt disallows this feed (/*/rss/*). Nothing fetched or saved.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
