"""tools/capture_play.py: parser, robots refusal and the shipped file. Offline; no network."""

import json
import sys

import pytest

from conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "tools"))
import capture_play  # noqa: E402

FIXTURE = (REPO_ROOT / "tests" / "fixtures" / "play_etsy.html").read_text()
ROBOTS = "User-agent: *\nDisallow: /store/getreviews\nDisallow: /store/search\nDisallow: /_\nAllow: /store/apps/details\n"


def test_parser_reads_rating_count_and_three_reviews():
    got = capture_play.parse(FIXTURE, "etsy")
    assert got["rating"] == 4.8 and got["review_count_text"] == "2.21M reviews"
    assert [r["stars"] for r in got["reviews"]] == [4, 4, 3]
    assert got["reviews"][0]["date"] == "2026-04-11"
    assert "&#39;" not in got["reviews"][0]["text"] and "it's SO frustrating" in got["reviews"][0]["text"]
    assert all(set(r) == {"stars", "date", "text"} for r in got["reviews"])


def test_parser_keeps_at_most_three_reviews_and_caps_text_at_240():
    review = ('<header><div aria-label="Rated 5 stars out of five stars"></div><span class="bp9Aid">May 1, 2026</span>'
              '</div></header><div class="h3YV2d">' + "word " * 100 + "</div>")
    page = FIXTURE.split('<div class="reviews">')[0] + review * 4 + "</body></html>"
    got = capture_play.parse(page, "etsy")
    assert len(got["reviews"]) == 3
    assert all(len(r["text"]) == 240 and r["text"].endswith("…") for r in got["reviews"])


def test_text_over_240_is_cut_with_an_ellipsis():
    cut = capture_play._cap("x" * 500)
    assert len(cut) == 240 and cut.endswith("…")
    assert capture_play._cap("short") == "short"


@pytest.mark.parametrize("page", ["<html><title>Etsy - Apps</title><body>changed markup</body></html>", "", "not html"])
def test_unparseable_page_gives_nulls(page):
    assert capture_play.parse(page, "etsy") == {"rating": None, "review_count_text": None, "reviews": []}


def test_title_mismatch_fails_closed():
    assert capture_play.parse(FIXTURE, "poshmark")["rating"] is None


def test_a_review_missing_its_date_is_skipped_not_guessed():
    page = FIXTURE.replace('class="bp9Aid">April 11, 2026', 'class="bp9Aid">sometime')
    assert len(capture_play.parse(page, "etsy")["reviews"]) == 2


def run_capture(pages, robots_text=ROBOTS):
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return robots_text
        return pages(url)

    out = capture_play.capture(fetch=fetch, pause=lambda s: None, today="2026-12-02")
    return out, calls


def test_capture_fetches_each_details_page_once_and_never_a_blocked_path():
    out, calls = run_capture(lambda url: FIXTURE)
    assert len(calls) == 1 + len(capture_play.COMPETITORS)
    assert len(set(calls)) == len(calls)
    assert all("/store/getreviews" not in c and "/store/search" not in c and "/_" not in c for c in calls)
    assert all(c.startswith("https://play.google.com/") for c in calls)
    # the fixture's title is Etsy's, so only Etsy parses; the others fail closed
    assert out["companies"]["Etsy"]["rating"] == 4.8
    assert out["companies"]["eBay"]["rating"] is None and "couldn't be parsed" in out["companies"]["eBay"]["note"]
    assert out["companies"]["Etsy"]["fetched"] == "2026-12-02"


def test_robots_refusal_fetches_nothing_for_that_app():
    blocked = "User-agent: *\nDisallow: /store/apps/details\n"
    out, calls = run_capture(lambda url: FIXTURE, robots_text=blocked)
    assert calls == ["https://play.google.com/robots.txt"]
    assert all(e["rating"] is None and "robots.txt" in e["note"] for e in out["companies"].values())


def test_a_failed_fetch_saves_nulls_with_a_note():
    def pages(url):
        raise OSError("down")
    out, _ = run_capture(pages)
    assert all(e["rating"] is None and "fetch failed" in e["note"] for e in out["companies"].values())


def test_unreadable_robots_txt_stops_everything():
    def fetch(url):
        raise OSError("no robots")
    with pytest.raises(OSError):
        capture_play.capture(fetch=fetch, pause=lambda s: None)


def test_the_capture_pauses_between_apps():
    pauses = []
    capture_play.capture(fetch=lambda u: ROBOTS if u.endswith("robots.txt") else FIXTURE,
                         pause=pauses.append, today="2026-12-02")
    assert len(pauses) == len(capture_play.COMPETITORS) - 1 and all(p >= 1 for p in pauses)


def test_the_shipped_play_file_has_the_agreed_shape():
    path = REPO_ROOT / "prebuilt" / "play.json"
    if not path.exists():
        pytest.skip("not captured yet")
    data = json.loads(path.read_text())
    assert set(data["companies"]) == set(capture_play.COMPETITORS)
    for name, e in data["companies"].items():
        assert e["link"].startswith("https://play.google.com/store/apps/details?id=")
        assert len(e["reviews"]) <= 3
        for r in e["reviews"]:
            assert set(r) == {"stars", "date", "text"} and len(r["text"]) <= 240 and 1 <= r["stars"] <= 5


def test_a_review_without_its_own_stars_is_skipped_not_given_a_neighbors():
    page = FIXTURE.replace('aria-label="Rated 4 stars out of five stars"', 'aria-label="no rating here"', 1)
    got = capture_play.parse(page, "etsy")["reviews"]
    assert len(got) == 2 and [r["stars"] for r in got] == [4, 3]


def test_a_redirect_is_refused_not_followed():
    import threading
    import urllib.error
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import robots

    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/_/blocked")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"should never be read")

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError, match="redirect"):
            robots.fetch(f"http://127.0.0.1:{server.server_port}/start")
    finally:
        server.shutdown()
    assert hits == ["/start"]


def test_capture_saves_nulls_when_a_page_redirects():
    import urllib.error

    def pages(url):
        raise urllib.error.HTTPError(url, 302, "redirect to https://play.google.com/_/x refused", None, None)
    out, _ = run_capture(pages)
    assert all(e["rating"] is None and "fetch failed" in e["note"] for e in out["companies"].values())


def test_a_redirected_robots_txt_stops_the_capture():
    import urllib.error

    def fetch(url):
        raise urllib.error.HTTPError(url, 301, "redirect refused", None, None)
    with pytest.raises(urllib.error.HTTPError):
        capture_play.capture(fetch=fetch, pause=lambda s: None)
