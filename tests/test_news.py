"""Role-aware news and the competition view (spec section 8).

Offline, no network. Real items here are fixtures written to a temp file, never
the captured prebuilt/news_real.json (one read-only content check at the end
looks at that file's shape if it exists).
"""

import json
from pathlib import Path

import pytest

from conftest import REPO_ROOT

SITUATION = REPO_ROOT / "docs" / "refoldly-situation.md"
ROLES = ("ceo", "product", "tech", "marketing", "finance")
OWNER = {"ceo": "rina", "product": "theo", "tech": "ishan", "marketing": "dalia", "finance": "peter"}
LINES = {"CEO": "ceo line", "Product": "product line", "Tech": "tech line",
         "Marketing": "marketing line", "Data and Finance": "finance line"}
NOTHING_INTERNAL = "Nothing internal on this yet"


def item(types, company="Etsy", urgency=1, topics=("fees",), **extra):
    base = {"id": "x-1", "tag": "Real", "saved": "2026-12-02", "date": "2026-11-30", "day": None,
            "company": company, "headline": "A headline", "publisher": "A Publisher",
            "link": "https://example.com/a", "summary": "One line.", "types": list(types),
            "urgency": urgency, "topics": list(topics), "outside_lines": LINES}
    base.update(extra)
    return base


def viewer(role):
    from app.access.session import Viewer
    return Viewer(member_key=OWNER[role], role=role, is_admin=False)


# --- the routing table ----------------------------------------------------

def _table_rows():
    lines = SITUATION.read_text().splitlines()
    start = lines.index("### News")
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("### "):
            break
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[2:]


TABLE = _table_rows()
TYPE_OF = {"We're in the news": ("press", "Refoldly"), "Rival product": ("product", "Etsy"),
           "Rival tech": ("tech", "Etsy"), "Rival price or fees": ("price", "Etsy"),
           "Rival policy or legal": ("policy", "Etsy"), "Rival deal or results": ("deal", "Etsy")}


def test_the_table_was_parsed():
    assert [r[0] for r in TABLE][:6] == list(TYPE_OF)


@pytest.mark.parametrize("row", TABLE[:6], ids=[r[0] for r in TABLE[:6]])
@pytest.mark.parametrize("col, role", list(enumerate(ROLES, start=1)))
def test_every_cell_of_the_routing_table(row, col, role):
    from app.news.routing import route
    kind, company = TYPE_OF[row[0]]
    expected = row[col] or None
    assert route(item([kind], company=company), role) == expected


def test_two_types_take_the_higher_cell():
    from app.news.routing import route
    # product: marketing full / tech brief. tech: tech full / marketing empty.
    both = item(["product", "tech"])
    assert route(both, "tech") == "full" and route(both, "marketing") == "full"
    assert route(both, "ceo") == "brief" and route(both, "finance") is None
    # policy + tech is the Etsy shape: finance has no cell in either.
    etsy = item(["policy", "tech"])
    assert [route(etsy, r) for r in ROLES] == ["full", "full", "full", "full", None]


def test_urgency_3_raises_only_the_ceo_to_full():
    from app.news.routing import route
    quiet = item(["product"])
    loud = item(["product"], urgency=3)
    assert route(quiet, "ceo") == "brief" and route(loud, "ceo") == "full"
    for role in ROLES[1:]:
        assert route(loud, role) == route(quiet, role)
    only_press = item(["press"], urgency=3)
    assert [route(only_press, r) for r in ROLES] == ["full", None, None, None, None]


def test_a_company_item_is_full_for_everyone():
    from app.news.routing import route
    assert [route(item(["price", "press"], company="Refoldly"), r) for r in ROLES] == ["full"] * 5


# --- stored content ---------------------------------------------------------

def test_validate_item_rejects_article_text_and_long_summaries():
    from app.news.store import validate_item
    validate_item(item(["policy"]))
    with pytest.raises(ValueError):
        validate_item(item(["policy"], body="the whole article"))
    with pytest.raises(ValueError):
        validate_item(item(["policy"], summary="x" * 241))
    with pytest.raises(ValueError):
        validate_item(item(["policy"], link="http://example.com/a"))
    with pytest.raises(ValueError):
        validate_item({**item(["policy"]), "types": ["gossip"]})


def test_no_item_holds_article_text(real_file):
    from app.news.store import ALLOWED_KEYS, all_items
    items = all_items()
    assert len(items) >= 5
    for it in items:
        assert set(it) <= ALLOWED_KEYS, it["id"]
        assert len(it["summary"]) <= 240
        assert it["tag"] in ("Real", "Simulated")


def test_every_real_item_has_an_https_link(real_file):
    from app.news.store import all_items
    real = [i for i in all_items() if i["tag"] == "Real"]
    assert real and all(i["link"].startswith("https://") for i in real)


# --- fixtures ----------------------------------------------------------------

ETSY = item(["policy", "tech"], id="rn-etsy", date="2026-11-23", urgency=2,
            headline="Etsy narrows its AI training terms",
            topics=["ai_training", "seller_content"])
BOARD = item(["deal"], id="rn-board", company="Poshmark", topics=["board"],
             headline="A rival result that only the CEO's private board file matches",
             date="2026-11-28")
PRICE = item(["price"], id="rn-price", company="eBay", topics=["audit"], date="2026-11-20")


@pytest.fixture
def real_file(tmp_path, monkeypatch):
    path = tmp_path / "news_real.json"
    path.write_text(json.dumps({"saved": ["2026-12-02"], "items": [ETSY, BOARD, PRICE]}))
    monkeypatch.setenv("COX_NEWS_REAL", str(path))
    return path


def card_ids(role, room, day):
    from app.news import cards
    return [c["id"] for c in cards(viewer(role), room, day)]


def card(role, item_id, room=None, day=13):
    from app.news import cards
    room = room or f"personal:{OWNER[role]}"
    found = [c for c in cards(viewer(role), room, day) if c["id"] == item_id]
    return found[0] if found else None


# --- cards ---------------------------------------------------------------------

def test_the_etsy_card_is_full_for_four_roles_and_absent_for_finance(team, real_file):
    for role in ("ceo", "product", "tech", "marketing"):
        c = card(role, "rn-etsy")
        assert c and c["level"] == "full"
    assert card("finance", "rn-etsy") is None


@pytest.mark.parametrize("role, doc", [("ceo", "rf-doc-13"), ("product", "rf-doc-14"),
                                       ("tech", "rf-doc-15"), ("marketing", "rf-doc-16")])
def test_the_first_inside_quote_is_the_readers_own_document(team, real_file, role, doc):
    c = card(role, "rn-etsy")
    assert c["inside"][0]["doc_id"] == doc
    assert c["inside"][0]["own"] is True
    assert 1 <= len(c["inside"]) <= 2
    assert all(q["quote"] and q["title"] for q in c["inside"])


def test_full_cards_carry_the_ranking_fields(team, real_file):
    c = card("ceo", "rn-etsy")
    assert c["first_own"] is True
    assert c["best_score"] == max(q["score"] for q in c["inside"]) > 0
    empty = [x for x in __import__("app.news", fromlist=["cards"]).cards(viewer("ceo"), "personal:rina", 13)
             if x["level"] == "full" and not x["inside"]]
    for x in empty:
        assert x["first_own"] is False and x["best_score"] == 0
    brief = [x for x in __import__("app.news", fromlist=["cards"]).cards(viewer("ceo"), "personal:rina", 13)
             if x["level"] == "brief"]
    assert all("best_score" not in x for x in brief)


def test_the_second_quote_is_someone_elses(team, real_file):
    c = card("ceo", "rn-etsy")
    assert len(c["inside"]) == 2
    assert c["inside"][1]["doc_id"] != "rf-doc-13" and c["inside"][1]["own"] is False


def test_brief_cards_carry_a_headline_and_link_only(team, real_file):
    c = card("ceo", "rn-board")           # deal: ceo full. use marketing for brief
    brief = card("marketing", "rn-board")
    assert c["level"] == "full" and brief["level"] == "brief"
    assert "inside" not in brief and "outside_line" not in brief
    assert brief["link"] and brief["headline"]


def test_the_outside_line_is_the_readers_role_line(team, real_file):
    assert card("tech", "rn-etsy")["outside_line"] == "tech line"
    assert card("ceo", "rn-etsy")["outside_line"] == "ceo line"


def test_no_internal_match_says_so(team, real_file):
    from app.news import cards
    c = [c for c in cards(viewer("finance"), "personal:peter", 13) if c["id"] == "rn-price"][0]
    assert c["inside"] == [] and c["nothing_internal"] == NOTHING_INTERNAL


def test_a_private_document_is_quoted_only_in_its_owners_personal_room(team, real_file):
    own = card("ceo", "rn-board")
    assert [q["doc_id"] for q in own["inside"]] == ["rf-doc-07"]
    assert card("ceo", "rn-board", room="team")["inside"] == []
    # nobody else's personal room reaches it either
    assert card("marketing", "rn-board")["level"] == "brief"
    # until it's shared
    team.share("rina", "ceo-board")
    assert [q["doc_id"] for q in card("ceo", "rn-board", room="team")["inside"]] == ["rf-doc-07"]


def test_simulated_items_follow_the_story_day_and_real_ones_ignore_it(team, real_file):
    assert "rf-news-01" not in card_ids("ceo", "personal:rina", 9)
    assert "rf-news-01" in card_ids("ceo", "personal:rina", 10)
    ids13 = card_ids("ceo", "personal:rina", 13)
    assert {"rf-news-01", "rf-news-02"} <= set(ids13)
    for day in (1, 9, 13, 30):
        assert "rn-etsy" in card_ids("ceo", "personal:rina", day)


def test_every_card_is_tagged(team, real_file):
    from app.news import cards
    for role in ROLES:
        for c in cards(viewer(role), f"personal:{OWNER[role]}", 13):
            assert c["tag"] in ("Real", "Simulated")
            if c["tag"] == "Real":
                assert c["label"] == "Real, saved Dec 2"
            else:
                assert c["label"] == "Simulated"


def test_finance_has_no_news_card_for_the_etsy_item_but_gets_simulated_press(team, real_file):
    ids = card_ids("finance", "personal:peter", 13)
    assert "rn-etsy" not in ids and "rf-news-01" in ids


# --- the routes -----------------------------------------------------------------

def test_get_news_returns_the_signed_in_members_cards(team, real_file):
    body = team.c["rina"].get("/news").json()
    ids = [c["id"] for c in body["cards"]]
    assert "rn-etsy" in ids and body["day"] == 13
    assert "rn-etsy" not in [c["id"] for c in team.c["peter"].get("/news").json()["cards"]]


def test_get_news_in_someone_elses_room_is_refused(team, real_file):
    assert team.c["rina"].get("/news", params={"room": "personal:theo"}).status_code == 403


def test_the_admin_has_no_news(team, real_file):
    from fastapi.testclient import TestClient
    from app.main import app
    from conftest import sign_in
    with TestClient(app) as admin:
        sign_in(admin, "admin")
        assert admin.get("/news").status_code == 403


def test_sharing_posts_the_card_to_the_team_room(team, real_file):
    r = team.c["theo"].post("/news/rn-etsy/share")
    assert r.status_code == 200, r.text
    msg = r.json()["message"]
    assert msg["room"] == "team" and msg["author"] == "theo"
    assert "Etsy narrows" in msg["body"] and "https://example.com/a" in msg["body"]
    # everyone in the team room sees it, finance included, because it was shared
    for who in ("peter", "rina"):
        shared = [m for m in team.thread(who, "team")["messages"] if m["id"] == msg["id"]][0]
        assert shared["news"]["id"] == "rn-etsy"
        assert shared["news"]["tag"] == "Real"
        assert "outside_line" not in shared["news"]


def test_a_shared_card_never_quotes_the_sharers_private_document(team, real_file):
    posted = team.c["rina"].post("/news/rn-board/share").json()["message"]
    assert "rf-doc-07" not in json.dumps(posted)
    for who in ("rina", "peter", "theo"):
        shared = [m for m in team.thread(who, "team")["messages"] if m["id"] == posted["id"]][0]
        assert shared["news"]["inside"] == []
        assert "rf-doc-07" not in json.dumps(shared)
        assert "board file" not in json.dumps(shared["news"]["inside"])


def test_unsharing_removes_a_quote_at_once(team, real_file):
    posted = team.c["theo"].post("/news/rn-etsy/share").json()["message"]

    def quoted():
        shared = [m for m in team.thread("rina", "team")["messages"] if m["id"] == posted["id"]][0]
        return {q["doc_id"] for q in shared["news"]["inside"]}

    assert "rf-doc-14" in quoted() or "rf-doc-13" in quoted()
    before = quoted()
    team.level("theo", "prod-listing-policy", "private")
    team.level("rina", "ceo-company", "private")
    after = quoted()
    assert "rf-doc-14" not in after and "rf-doc-13" not in after
    assert after != before
    team.share("theo", "prod-listing-policy")
    assert "rf-doc-14" in {q["doc_id"] for q in
                           card("product", "rn-etsy", room="team")["inside"]}


def test_sharing_an_item_you_cannot_see_is_not_found(team, real_file):
    assert team.c["peter"].post("/news/rn-etsy/share").status_code == 404
    assert team.c["rina"].post("/news/no-such-item/share").status_code == 404
    team.day(9)
    assert team.c["rina"].post("/news/rf-news-01/share").status_code == 404


def test_sharing_needs_a_session(team, real_file):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.post("/news/rn-etsy/share").status_code == 401
        assert anon.get("/news").status_code == 401
        assert anon.get("/rivals").status_code == 401  # alias of /competition


# --- the competition view -----------------------------------------------------------

def _play(**over):
    entry = {"package": "com.x", "link": "https://play.google.com/store/apps/details?id=com.x&hl=en_US&gl=US",
             "fetched": "2026-12-02", "rating": 4.8, "review_count_text": "2.21M reviews",
             "reviews": [{"stars": 4, "date": "2026-04-11", "text": "Good."}] * 3}
    entry.update(over)
    return entry


@pytest.fixture
def play_file(tmp_path, monkeypatch):
    path = tmp_path / "play.json"
    path.write_text(json.dumps({
        "source": "Google Play public app pages", "fetched": "2026-12-02",
        "companies": {"Etsy": _play(), "ThredUp": _play(rating=None, review_count_text=None, reviews=[])}}))
    monkeypatch.setenv("COX_PLAY", str(path))
    return path


@pytest.mark.parametrize("path", ["/competition", "/rivals"])
def test_competition_shape_per_company(team, real_file, play_file, path):
    body = team.c["rina"].get(path).json()
    by = {c["company"]: c for c in body["companies"]}
    assert list(by) == ["eBay", "Etsy", "Poshmark", "Depop", "ThredUp", "Mercari"]
    etsy = by["Etsy"]["android"]
    assert set(etsy) == {"rating", "review_count_text", "link", "fetched", "reviews"}
    assert etsy["rating"] == 4.8 and etsy["review_count_text"] == "2.21M reviews"
    assert len(etsy["reviews"]) == 3 and set(etsy["reviews"][0]) == {"stars", "date", "text"}
    assert by["ThredUp"]["android"]["rating"] is None and by["ThredUp"]["android"]["reviews"] == []
    assert by["eBay"]["android"] is None
    assert "reviews" not in by["Etsy"] and "low_pct" not in json.dumps(body)


def test_competition_lists_the_saved_news_for_each_company(team, real_file, play_file):
    by = {c["company"]: c for c in team.c["peter"].get("/competition").json()["companies"]}
    assert [n["id"] for n in by["Etsy"]["news"]] == ["rn-etsy"]
    assert by["Etsy"]["news"][0]["tag"] == "Real"
    assert [n["id"] for n in by["eBay"]["news"]] == ["rn-price"]
    assert [n["id"] for n in by["Poshmark"]["news"]] == ["rn-board"]
    assert by["ThredUp"]["news"] == []


def test_competition_without_a_play_file_still_answers(team, real_file, monkeypatch, tmp_path):
    monkeypatch.setenv("COX_PLAY", str(tmp_path / "missing.json"))
    body = team.c["rina"].get("/competition").json()
    assert len(body["companies"]) == 6
    assert all(c["android"] is None for c in body["companies"])


def test_competition_is_for_signed_in_people_only(team):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.get("/competition").status_code == 401


# --- the shipped files (shape only) --------------------------------------------------

def test_the_shipped_real_news_file_is_clean():
    path = REPO_ROOT / "prebuilt" / "news_real.json"
    if not path.exists():
        pytest.skip("not captured yet")
    from app.news.store import validate_item
    data = json.loads(Path(path).read_text())
    for it in data["items"]:
        validate_item(it)
        assert it["tag"] == "Real" and it["day"] is None


def test_no_saved_outside_line_talks_about_the_summary():
    from app.news.store import all_items
    for it in all_items():
        for role, line in it["outside_lines"].items():
            assert "summary" not in line.lower(), (it["id"], role)
            assert "opt-out" not in line.lower() or it["company"] != "Etsy", (it["id"], role)


def test_a_missing_outside_line_shows_no_line(team, real_file, monkeypatch):
    from app.news import cards, store
    items = store.real_items()
    items[0]["outside_lines"] = {}
    monkeypatch.setattr(store, "real_items", lambda: items)
    c = [c for c in cards(viewer("ceo"), "personal:rina", 13) if c["id"] == items[0]["id"]][0]
    assert c["outside_line"] is None


def test_the_reviews_tool_refuses_without_fetching(monkeypatch, capsys):
    import sys
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    import capture_reviews
    import robots

    def boom(*a, **k):
        raise AssertionError("network call")
    monkeypatch.setattr(robots, "fetch", boom)
    monkeypatch.setattr(robots, "check", boom)
    assert capture_reviews.main() == 2
    assert "Refused" in capsys.readouterr().out
    assert not (REPO_ROOT / "prebuilt" / "reviews.json").exists()
