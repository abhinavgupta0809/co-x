"""Role dashboards: widget values, order, quotes and the break banner.

The situation doc (docs/refoldly-situation.md, section 5) is the source of
truth. Its "Every widget" and "Widget order" tables are parsed here, so a
change to either table shows up as a failing test.
"""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import CODES, DEMO_DATA

REPO_ROOT = Path(__file__).resolve().parent.parent
SITUATION = REPO_ROOT / "docs" / "refoldly-situation.md"
SOURCE_TEXT = REPO_ROOT / "demo_data" / "refoldly" / "source"

ROLE = {"CEO": "ceo", "Product": "product", "Tech": "tech", "Marketing": "marketing",
        "Finance": "finance"}
OWNER = {"ceo": "rina", "product": "theo", "tech": "ishan", "marketing": "dalia",
         "finance": "peter"}
DAYS = (9, 13, 20, 30)


def _h(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _table(heading: str) -> list[list[str]]:
    """Body rows of the first markdown table under `heading`."""
    lines = SITUATION.read_text().splitlines()
    start = lines.index(heading)
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("### ") or line.startswith("## "):
            break
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[2:]  # drop header and divider


WIDGET_ROWS = _table("### Every widget, its source and its value")
ORDER_ROWS = _table("### Widget order")


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("COX_PROVIDER", "offline")
    monkeypatch.setenv("COX_STORAGE", str(tmp_path / "storage"))
    monkeypatch.setenv("COX_DATABASE_URL", f"sqlite:///{tmp_path / 'state.db'}")
    monkeypatch.setenv("COX_DEMO_DATA", str(DEMO_DATA))
    monkeypatch.setenv("COX_PREBUILT", "")
    monkeypatch.setenv("COX_CODE_HASHES", ",".join(f"{k}:{_h(c)}" for k, c in CODES.items()))
    from app.api import session as api_session
    from app.store import db
    db._ready.clear()
    api_session.clear_rate_limit()
    yield tmp_path
    db._ready.clear()
    api_session.clear_rate_limit()


@pytest.fixture
def client(app_env):
    from app.main import app
    with TestClient(app) as c:
        yield c


def ids(board):
    return [w["id"] for w in board["widgets"]]


def by_title(board, title):
    matches = [w for w in board["widgets"] if w["title"] == title]
    titles = [w["title"] for w in board["widgets"]]
    assert len(matches) == 1, f"{title!r} not found once in {titles}"
    return matches[0]


def set_level(collection_id, level):
    from app.store import repo
    from app.store.db import app_engine
    repo.set_level(app_engine(), collection_id, level)


# --- the brief's minimum -------------------------------------------------

def test_break_order_ceo(app_env):
    from app.dashboards.widgets import dashboard
    assert ids(dashboard("ceo", "rina", 13))[:3] == ["what_broke", "revenue_at_risk", "who_owns_it"]


def test_rollback_order_finance(app_env):
    from app.dashboards.widgets import dashboard
    assert ids(dashboard("finance", "peter", 20))[0] == "rebate_cost"


def test_fees2_link_on_top_day_30(app_env):
    from app.dashboards.widgets import dashboard
    assert ids(dashboard("product", "theo", 30))[0] == "fees2_link"


# --- the situation doc's tables ------------------------------------------

def test_tables_parsed():
    assert len(WIDGET_ROWS) == 27
    assert len(ORDER_ROWS) == 5


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("row", WIDGET_ROWS, ids=[f"{r[0]}-{r[1]}" for r in WIDGET_ROWS])
def test_every_widget_matches_the_situation_doc(app_env, row, day):
    from app.dashboards.widgets import dashboard
    role_name, title, source, *values = row
    role = ROLE[role_name]
    expected = dict(zip(DAYS, values))[day]
    widget = by_title(dashboard(role, OWNER[role], day), title)
    assert widget["text"] == expected
    assert widget["source"] == source


@pytest.mark.parametrize("col, day", [(1, 9), (2, 13), (3, 20), (4, 30)])
@pytest.mark.parametrize("row", ORDER_ROWS, ids=[r[0] for r in ORDER_ROWS])
def test_widget_order_matches_the_situation_doc(app_env, row, col, day):
    from app.dashboards.widgets import dashboard
    role = ROLE[row[0]]
    expected = [t.strip() for t in row[col].replace("**", "").split(",")]
    board = dashboard(role, OWNER[role], day)
    assert [w["title"] for w in board["widgets"]] == expected


def test_widget_shape(app_env):
    from app.dashboards.widgets import dashboard
    board = dashboard("ceo", "rina", 13)
    assert set(board) >= {"day", "alert", "banner", "widgets"}
    for w in board["widgets"]:
        assert set(w) >= {"id", "title", "value", "baseline", "change", "spark", "quote", "source"}


# --- break banner --------------------------------------------------------

def test_banner_on_the_break_day(app_env):
    from app.dashboards.widgets import dashboard
    board = dashboard("tech", "ishan", 13)
    assert board["alert"] is True
    assert board["banner"] == "Checkout completion is 22.4% below baseline"


@pytest.mark.parametrize("day", [9, 23, 30])
def test_no_banner_when_the_alert_is_off(app_env, day):
    from app.dashboards.widgets import dashboard
    board = dashboard("tech", "ishan", day)
    assert board["alert"] is False and board["banner"] is None


@pytest.mark.parametrize("day, note", [(12, None), (13, "First day past the 15% line."), (14, None)])
def test_first_day_note_comes_from_the_break_series(app_env, day, note):
    from app.dashboards.widgets import dashboard
    assert dashboard("tech", "ishan", day)["banner_note"] == note


def test_moving_the_day_from_13_to_9_removes_the_banner(client):
    from app.store import repo
    from app.store.db import app_engine
    client.post("/join", json={"code": CODES["peter"]})
    repo.set_day(app_engine(), 13)
    board = client.get("/dashboard").json()
    assert board["day"] == 13
    assert board["banner"] == "Checkout completion is 22.4% below baseline"
    assert ids(board)[0] == "segment_that_dropped"
    repo.set_day(app_engine(), 9)
    board = client.get("/dashboard").json()
    assert board["day"] == 9 and board["banner"] is None and board["alert"] is False
    assert ids(board)[0] == "fee_revenue"


def test_dashboard_needs_a_session(client):
    assert client.get("/dashboard").status_code == 401


def test_admin_gets_403(client):
    client.post("/join", json={"code": CODES["admin"]})
    r = client.get("/dashboard")
    assert r.status_code == 403
    assert "admin" in r.json()["detail"].lower()


# --- quotes follow the personal-room rule --------------------------------

QUOTING = [("ceo", "who_owns_it", "ceo-board"), ("product", "prd_assumption", "prod-prd"),
           ("tech", "deferred_fix", "tech-release-gap"),
           ("marketing", "campaign_to_pause", "mkt-campaign"),
           ("finance", "flat_conversion", "fin-fee-model")]
# Words only the private document supplies.
DOC_ONLY = {"who_owns_it": ["costed", "promised"], "prd_assumption": ["60%", "planned"],
            "deferred_fix": ["in 4.3", "store review", "Deferred to"],
            "campaign_to_pause": ["Keep More,", "planned", "live", "off since"],
            "flat_conversion": ["no change", "holds conversion"]}


@pytest.mark.parametrize("role, widget_id, collection", QUOTING)
def test_owner_sees_their_own_private_quote(app_env, role, widget_id, collection):
    from app.dashboards.widgets import dashboard
    w = next(w for w in dashboard(role, OWNER[role], 13)["widgets"] if w["id"] == widget_id)
    assert w["quote"] is not None
    assert w["quote"]["collection"] == collection


@pytest.mark.parametrize("role, widget_id, collection", QUOTING)
def test_private_quote_of_another_member_is_hidden(app_env, role, widget_id, collection):
    from app.dashboards.widgets import dashboard
    other = "rina" if role != "ceo" else "theo"
    w = next(w for w in dashboard(role, other, 13)["widgets"] if w["id"] == widget_id)
    assert w["quote"] is None
    # Words that only the private document supplies stay out too.
    for secret in DOC_ONLY[widget_id]:
        assert secret not in str(w), secret


def test_quote_shows_once_the_owner_shares(app_env):
    from app.dashboards.widgets import dashboard
    assert by_title(dashboard("product", "rina", 13), "PRD assumption")["quote"] is None
    set_level("prod-prd", "team")
    w = by_title(dashboard("product", "rina", 13), "PRD assumption")
    assert w["quote"]["collection"] == "prod-prd"
    assert w["text"] == "2.6% vs 60% planned"


def test_numbers_still_show_without_the_quote(app_env):
    from app.dashboards.widgets import dashboard
    w = by_title(dashboard("product", "rina", 13), "PRD assumption")
    assert w["text"] == "2.6%"
    assert round(w["value"], 1) == 2.6


def test_off_collection_hides_even_the_owners_quote(app_env):
    from app.dashboards.widgets import dashboard
    set_level("fin-fee-model", "off")
    w = by_title(dashboard("finance", "peter", 13), "Flat conversion")
    assert w["quote"] is None


@pytest.mark.parametrize("role, title, doc_day", [("ceo", "Who owns it", 3),
                                                  ("product", "PRD assumption", 5)])
def test_quote_waits_for_the_documents_day(app_env, role, title, doc_day):
    from app.dashboards.widgets import dashboard
    assert by_title(dashboard(role, OWNER[role], doc_day - 1), title)["quote"] is None
    assert by_title(dashboard(role, OWNER[role], doc_day), title)["quote"] is not None


def test_quotes_are_verbatim_from_the_documents(app_env):
    from app.dashboards.widgets import dashboard
    source = "\n".join(p.read_text() for p in SOURCE_TEXT.glob("*.txt"))
    for role, widget_id, _ in QUOTING:
        w = next(w for w in dashboard(role, OWNER[role], 13)["widgets"] if w["id"] == widget_id)
        assert w["quote"]["text"] in source, w["quote"]["text"]


def test_who_owns_it_links_follow_sharing(app_env):
    from app.dashboards.widgets import dashboard
    w = by_title(dashboard("ceo", "rina", 13), "Who owns it")
    assert {o["member"] for o in w["detail"]["owners"]} == {"ishan", "theo", "peter", "dalia"}
    assert not any(o["linked"] for o in w["detail"]["owners"])
    set_level("tech-release-gap", "team")
    w = by_title(dashboard("ceo", "rina", 13), "Who owns it")
    assert [o["member"] for o in w["detail"]["owners"] if o["linked"]] == ["ishan"]


# --- nothing after the story day -----------------------------------------

def test_sparks_stop_at_the_story_day(app_env):
    from app.dashboards.widgets import dashboard
    w = by_title(dashboard("ceo", "rina", 13), "What broke")
    assert w["spark"][-4:] == [59.8, 56.5, 54.2, 48.1]
    w = by_title(dashboard("marketing", "dalia", 13), "Sellers leaving")
    assert w["spark"][-5:] == [11, 12, 11, 11, 88]


def test_fees2_link_is_absent_before_day_30(app_env):
    from app.dashboards.widgets import dashboard
    for day in (9, 13, 20, 29):
        assert "fees2_link" not in ids(dashboard("product", "theo", day))


@pytest.mark.parametrize("day", [0, 31])
def test_day_out_of_range(app_env, day):
    from app.dashboards.widgets import dashboard
    with pytest.raises(ValueError):
        dashboard("ceo", "rina", day)


def test_every_day_renders_for_every_role(app_env):
    from app.dashboards.widgets import dashboard
    for role, member in OWNER.items():
        for day in range(1, 31):
            board = dashboard(role, member, day)
            assert board["day"] == day and board["widgets"]


def test_quotes_carry_the_chunk_that_holds_their_text(team):
    quotes = [w["quote"] for w in team.c["theo"].get("/dashboard").json()["widgets"] if w["quote"]]
    assert quotes and all(q["chunk_id"].startswith(q["doc_id"]) for q in quotes)
