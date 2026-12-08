"""Data tab: the day-filtered query runner, the catalog, split visibility and layouts.

The runner opens prebuilt/refoldly.sqlite read-only, puts TEMP views with the
base tables' names in front of it (rows dated on or before the story day only),
and runs one SELECT under an authorizer, a time limit and a row cap.
"""

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import CODES, DEMO_DATA

REPO_ROOT = Path(__file__).resolve().parent.parent
QUERY_DIR = DEMO_DATA / "queries"
DAYS = (1, 9, 13, 30)
TABLES = ("fee_policies", "users", "listings", "checkout_sessions", "orders", "payouts",
          "support_tickets", "app_events")
SPLIT_QUERIES = {"02_checkout_completion_by_app_version", "03_paused_versus_live_group",
                 "04_where_buyers_quit"}
SPLIT_ROLES = {"ishan", "peter"}
OTHERS = ("rina", "theo", "dalia")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def iso(day):
    return f"2026-11-{day:02d}"


def saved_ids():
    return sorted(p.stem for p in QUERY_DIR.glob("*.sql"))


def dated_values(columns, rows):
    """Every (column, value) that looks like a date or timestamp."""
    for row in rows:
        for col, v in zip(columns, row):
            if isinstance(v, str) and DATE.match(v):
                yield col, v


def assert_nothing_after(result, day):
    late = [(c, v) for c, v in dated_values(result["columns"], result["rows"]) if v[:10] > iso(day)]
    assert not late, f"values after {iso(day)}: {late[:5]}"


def raw(sql):
    conn = sqlite3.connect(f"{(REPO_ROOT / 'prebuilt' / 'refoldly.sqlite').as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


# --- the runner ----------------------------------------------------------

def test_there_are_eleven_saved_queries():
    from app.datatab.catalog import saved_queries
    assert [q.id for q in saved_queries()] == saved_ids()
    assert len(saved_ids()) == 11
    for q in saved_queries():
        assert q.title and not q.title.startswith("--")
        body = "\n".join(l for l in q.sql.splitlines() if not l.startswith("--"))
        assert body.lstrip().upper().startswith(("SELECT", "WITH"))


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("query_id", saved_ids())
def test_every_saved_query_runs_and_stops_at_the_story_day(query_id, day):
    from app.datatab.catalog import query_by_id
    from app.datatab.runner import run_query
    result = run_query(query_by_id(query_id).sql, day)
    assert result["columns"]
    assert result["chart_hint"] in {"line", "bar", "table"}
    assert_nothing_after(result, day)


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("table", TABLES)
def test_every_table_holds_nothing_after_the_story_day(table, day):
    from app.datatab.runner import day_connection
    with day_connection(day) as conn:
        cur = conn.execute(f"SELECT * FROM {table}")
        columns = [d[0] for d in cur.description]
        rows = cur.fetchall()
    assert rows
    assert_nothing_after({"columns": columns, "rows": rows}, day)


@pytest.mark.parametrize("day", (9, 13))
def test_joins_across_every_table_hold_nothing_after_the_story_day(day):
    from app.datatab.runner import day_connection
    sql = """
        SELECT o.*, p.*, c.*, b.*, s.*, l.*, f.*, t.*
        FROM orders o
        JOIN payouts p ON p.order_id = o.order_id
        JOIN checkout_sessions c ON c.session_id = o.session_id
        JOIN users b ON b.user_id = o.buyer_id
        JOIN users s ON s.user_id = o.seller_id
        JOIN listings l ON l.listing_id = o.listing_id
        JOIN fee_policies f ON f.policy_id = o.policy_id
        LEFT JOIN support_tickets t ON t.order_id = o.order_id
    """
    with day_connection(day) as conn:
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchall()
    assert rows
    assert_nothing_after({"columns": columns, "rows": rows}, day)
    with day_connection(day) as conn:
        events = conn.execute("SELECT max(e.event_date) FROM app_events e JOIN users u "
                              "ON u.platform = e.platform").fetchone()[0]
    assert events <= iso(day)


def test_the_views_cut_rows_by_their_own_date_column():
    from app.datatab.runner import day_connection
    with day_connection(13) as conn:
        assert conn.execute("SELECT max(order_date) FROM orders").fetchone()[0] == iso(13)
        assert conn.execute("SELECT max(session_date) FROM checkout_sessions").fetchone()[0] == iso(13)
        assert conn.execute("SELECT max(date(created_at)) FROM payouts").fetchone()[0] <= iso(13)
        n13 = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert n13 == raw(f"SELECT COUNT(*) FROM orders WHERE order_date <= '{iso(13)}'")[0][0]
    assert n13 < raw("SELECT COUNT(*) FROM orders")[0][0]


def test_end_of_month_status_columns_are_recomputed_or_hidden():
    from app.datatab.runner import QueryError, day_connection, run_query
    # Day 30 is the end of the month, so the recomputed columns match what's stored.
    with day_connection(30) as conn:
        for table, key, col in (("orders", "order_id", "order_status"),
                                ("listings", "listing_id", "status"),
                                ("support_tickets", "ticket_id", "status")):
            mine = dict(conn.execute(f"SELECT {key}, {col} FROM {table}").fetchall())
            stored = dict(raw(f"SELECT {key}, {col} FROM {table}"))
            assert mine == stored, table
    # On day 13 nothing is refunded, sold, pulled or solved after day 13.
    with day_connection(13) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders WHERE order_status = 'refunded' "
                            f"AND (refunded_at IS NULL OR date(refunded_at) > '{iso(13)}')").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM orders WHERE refund_amount > 0 "
                            "AND refunded_at IS NULL").fetchone()[0] == 0
        early = conn.execute("SELECT COUNT(*) FROM listings WHERE status = 'sold'").fetchone()[0]
        assert early < raw("SELECT COUNT(*) FROM listings WHERE status = 'sold'")[0][0]
        assert conn.execute("SELECT COUNT(*) FROM support_tickets WHERE status = 'solved' "
                            "AND solved_at IS NULL").fetchone()[0] == 0
    # Payout status can't be dated (a reversal has no timestamp), so it isn't there at all.
    with pytest.raises(QueryError):
        run_query("SELECT status FROM payouts", 30)


def test_a_reprice_after_the_story_day_shows_the_original_price():
    from app.datatab.runner import day_connection
    later = raw("SELECT listing_id, original_list_price FROM listings "
                "WHERE date(listed_at) <= '2026-11-09' AND date(repriced_at) > '2026-11-09' LIMIT 1")
    assert later, "no listing repriced after day 9 in the data"
    listing_id, original = later[0]
    with day_connection(9) as conn:
        price, repriced = conn.execute("SELECT list_price, repriced_at FROM listings "
                                       "WHERE listing_id = ?", (listing_id,)).fetchone()
    assert price == original and repriced is None


def test_future_policy_end_dates_are_hidden():
    from app.datatab.runner import run_query
    rows = run_query("SELECT policy_id, ends_on FROM fee_policies ORDER BY policy_id", 11)["rows"]
    assert rows == [[1, "2026-11-09"], [2, None]]


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "UPDATE orders SET item_price = 0",
    "INSERT INTO orders (order_id) VALUES ('x')",
    "CREATE TABLE x (a)",
    "CREATE TEMP TABLE x AS SELECT 1",
    "DROP VIEW orders",
    "ATTACH DATABASE 'file::memory:' AS other",
    "DETACH DATABASE main",
    "PRAGMA table_info(orders)",
    "PRAGMA query_only = 0",
    "SELECT * FROM pragma_table_info('orders')",
    "SELECT * FROM pragma_database_list",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM sqlite_temp_master",
    "SELECT * FROM sqlite_schema",
    "SELECT * FROM main.orders",
    "SELECT * FROM temp.sqlite_master",
    "WITH orders AS (SELECT * FROM main.orders) SELECT max(order_date) FROM orders",
    "SELECT load_extension('x')",
    "SELECT randomblob(8)",
    "SELECT 1; SELECT 2",
    "SELECT 1; DELETE FROM orders",
    "BEGIN",
    "VACUUM",
    "ANALYZE",
    "REINDEX",
    "SAVEPOINT a",
    "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n",
    "SELECT * FROM nosuchtable",
    "",
    "   ",
])
def test_the_runner_refuses_anything_but_one_select_over_the_views(sql):
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused):
        run_query(sql, 13)


def test_the_base_tables_are_out_of_reach_by_any_schema_name():
    """The file is attached under a random name, and even a right guess is refused."""
    from app.datatab import runner
    with runner.day_connection(13) as conn:
        schemas = [r[1] for r in conn.execute("PRAGMA database_list")]
    attached = [s for s in schemas if s not in ("main", "temp")]
    assert len(attached) == 1
    with runner.day_connection(13) as conn:
        again = [r[1] for r in conn.execute("PRAGMA database_list")]
    assert again != schemas, "the attached name should change per connection"
    for guess in ("main", "src", "refoldly", attached[0]):
        with pytest.raises(runner.QueryRefused):
            runner.run_query(f"SELECT COUNT(*) FROM {guess}.orders", 13)


def test_naming_the_attached_file_is_refused_even_with_the_right_name(monkeypatch):
    from app.datatab import runner
    monkeypatch.setattr(runner.secrets, "token_hex", lambda n: "known0name")
    for sql in ("SELECT COUNT(*) FROM src_known0name.orders",
                'WITH orders AS (SELECT * FROM "SRC_KNOWN0NAME".orders) SELECT COUNT(*) FROM orders'):
        with pytest.raises(runner.QueryRefused):
            runner.run_query(sql, 13)


def test_the_guard_alone_refuses_a_cte_that_names_the_attached_file():
    """Belt and braces: with the text check out of the way, the guard's own rules
    still only let a view read its base table, and record nothing for it."""
    from app.datatab import runner
    with runner.day_connection(13) as conn:
        schema = [r[1] for r in conn.execute("PRAGMA database_list")][-1]
        guard = runner._Guard(schema)
        conn.set_authorizer(guard)
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(f"SELECT COUNT(*) FROM {schema}.orders").fetchall()
        assert guard.refused


def test_errors_are_refusals_with_a_reason():
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused) as error:
        run_query("DELETE FROM orders", 13)
    assert str(error.value)
    with pytest.raises(QueryRefused, match="one statement"):
        run_query("SELECT 1; SELECT 2", 13)


def test_a_slow_query_times_out():
    from app.datatab.runner import QueryTimeout, run_query
    start = time.monotonic()
    with pytest.raises(QueryTimeout):
        run_query("SELECT COUNT(*) FROM app_events a, app_events b, app_events c", 30,
                  timeout_s=0.3)
    assert time.monotonic() - start < 3


def test_the_default_timeout_is_five_seconds():
    from app.datatab import runner
    assert runner.TIMEOUT_S == 5.0 and runner.MAX_ROWS == 500


def test_results_stop_at_500_rows():
    from app.datatab.runner import run_query
    result = run_query("SELECT order_id FROM orders", 30)
    assert len(result["rows"]) == 500 and result["truncated"] is True
    small = run_query("SELECT policy_id FROM fee_policies", 30)
    assert len(small["rows"]) == 5 and small["truncated"] is False


def test_the_runner_records_every_column_read():
    from app.datatab.catalog import query_by_id
    from app.datatab.runner import run_query
    result = run_query(query_by_id("02_checkout_completion_by_app_version").sql, 13)
    assert ("checkout_sessions", "app_version") in result["read_columns"]
    assert ("checkout_sessions", "session_date") in result["read_columns"]
    star = run_query("SELECT * FROM fee_policies", 13)["read_columns"]
    assert ("fee_policies", "applies_to_group") in star
    cte = run_query("WITH d AS (SELECT platform FROM users) SELECT COUNT(*) FROM d", 13)
    assert ("users", "platform") in cte["read_columns"]


def test_the_runner_takes_parameters_safely_and_rejects_bad_days():
    from app.datatab.runner import run_query
    with pytest.raises(ValueError):
        run_query("SELECT 1", 0)
    with pytest.raises(ValueError):
        run_query("SELECT 1", 31)


@pytest.mark.parametrize("query_id, hint", [
    ("01_payout_per_order_by_day", "line"),
    ("02_checkout_completion_by_app_version", "line"),
    ("03_paused_versus_live_group", "bar"),
    ("04_where_buyers_quit", "bar"),
    ("06_fee_revenue_and_payouts", "table"),
    ("07_break_alert", "line"),
    ("09_did_sellers_lower_prices", "table"),
    ("10_visits_errors_rating_by_day", "line"),
])
def test_chart_hints(query_id, hint):
    from app.datatab.catalog import query_by_id
    from app.datatab.runner import run_query
    assert run_query(query_by_id(query_id).sql, 30)["chart_hint"] == hint


def test_chart_hint_rules():
    from app.datatab.runner import chart_hint
    assert chart_hint(["day", "n"], [["2026-11-01", 3], ["2026-11-02", 4]]) == "line"
    assert chart_hint(["topic", "n"], [["fees", 3], ["app_bug", 4]]) == "bar"
    assert chart_hint(["a", "b"], [[1, 2]]) == "table"
    assert chart_hint(["day", "note"], [["2026-11-01", "x"]]) == "table"
    assert chart_hint(["day", "n"], []) == "table"


# --- split classification ------------------------------------------------

def test_split_queries_are_the_ones_reading_a_breakdown_column():
    from app.datatab.catalog import saved_queries
    assert {q.id for q in saved_queries() if q.split} == SPLIT_QUERIES


def test_split_columns_cover_the_breakdowns():
    from app.datatab.catalog import SPLIT_COLUMNS, is_split
    for col in (("checkout_sessions", "app_version"), ("checkout_sessions", "platform"),
                ("checkout_sessions", "abandoned_step"), ("users", "fee_group"),
                ("users", "platform"), ("fee_policies", "applies_to_group"),
                ("app_events", "app_version"), ("app_events", "platform")):
        assert col in SPLIT_COLUMNS
    assert is_split({("orders", "order_date"), ("users", "fee_group")})
    assert not is_split({("orders", "order_date")})


def test_no_model_call_anywhere_in_the_data_tab():
    for path in (REPO_ROOT / "app" / "datatab").glob("*.py"):
        text = path.read_text()
        for word in ("providers", "ask_llm", "openai", "synthesis"):
            assert word not in text, f"{path.name} mentions {word}"
    assert "providers" not in (REPO_ROOT / "app" / "api" / "datatab.py").read_text()


# --- HTTP ----------------------------------------------------------------

def _h(code):
    return hashlib.sha256(code.encode()).hexdigest()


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
def clients(app_env):
    from contextlib import ExitStack
    from app.main import app
    with ExitStack() as stack:
        out = {}
        for who in ("rina", "theo", "ishan", "dalia", "peter", "admin"):
            c = stack.enter_context(TestClient(app))
            r = c.post("/join", json={"code": CODES[who]})
            assert r.status_code == 200, r.text
            out[who] = c
        yield out


def set_day(day):
    from app.store import repo
    from app.store.db import app_engine
    repo.set_day(app_engine(), day)


def test_data_routes_need_a_session(app_env):
    from app.main import app
    with TestClient(app) as c:
        for path in ("/data/catalog", "/data/layout", "/data/query/01_payout_per_order_by_day"):
            assert c.get(path).status_code == 401
        assert c.put("/data/layout", json={"widgets": []}).status_code == 401


def test_catalog_lists_eight_tables_and_the_saved_queries(clients):
    set_day(14)       # every saved query is offered by then
    cat = clients["ishan"].get("/data/catalog").json()
    assert cat["day"] == 14 and cat["can_see_splits"] is True
    assert [t["name"] for t in cat["tables"]] == sorted(TABLES)
    assert {q["id"] for q in cat["queries"]} == set(saved_ids())
    for q in cat["queries"]:
        assert q["title"] and q["sql"] and q["chart_hint"] in {"line", "bar", "table"}
        assert q["split"] == (q["id"] in SPLIT_QUERIES)
    orders = next(t for t in cat["tables"] if t["name"] == "orders")
    assert orders["rows"] == raw(f"SELECT COUNT(*) FROM orders WHERE order_date <= '{iso(14)}'")[0][0]
    names = [c["name"] for c in orders["columns"]]
    assert "order_status" in names and "item_price" in names
    assert next(c for c in orders["columns"] if c["name"] == "item_price")["description"]
    payouts = next(t for t in cat["tables"] if t["name"] == "payouts")
    assert "status" not in [c["name"] for c in payouts["columns"]]


def test_row_counts_follow_the_story_day(clients):
    set_day(9)
    nine = {t["name"]: t["rows"] for t in clients["theo"].get("/data/catalog").json()["tables"]}
    set_day(13)
    thirteen = {t["name"]: t["rows"] for t in clients["theo"].get("/data/catalog").json()["tables"]}
    assert thirteen["orders"] > nine["orders"]
    assert thirteen["checkout_sessions"] > nine["checkout_sessions"]


@pytest.mark.parametrize("who", OTHERS + ("admin",))
def test_others_never_see_split_items(clients, who):
    from app.datatab.catalog import SPLIT_COLUMNS
    cat = clients[who].get("/data/catalog").json()
    assert cat["can_see_splits"] is False
    assert not {q["id"] for q in cat["queries"]} & SPLIT_QUERIES
    for t in cat["tables"]:
        for c in t["columns"]:
            assert (t["name"], c["name"]) not in SPLIT_COLUMNS
    for query_id in SPLIT_QUERIES:
        r = clients[who].get(f"/data/query/{query_id}")
        assert r.status_code == 403, (who, query_id)


@pytest.mark.parametrize("who", sorted(SPLIT_ROLES))
def test_tech_and_finance_see_split_items(clients, who):
    from app.datatab.catalog import SPLIT_COLUMNS
    set_day(14)       # every split query is offered by then
    cat = clients[who].get("/data/catalog").json()
    assert {q["id"] for q in cat["queries"]} >= SPLIT_QUERIES
    shown = {(t["name"], c["name"]) for t in cat["tables"] for c in t["columns"]}
    assert SPLIT_COLUMNS <= shown
    for query_id in SPLIT_QUERIES:
        r = clients[who].get(f"/data/query/{query_id}")
        assert r.status_code == 200 and r.json()["split"] is True


def test_query_follows_the_story_day(clients):
    set_day(9)
    r = clients["theo"].get("/data/query/01_payout_per_order_by_day").json()
    assert r["day"] == 9 and r["rows"][-1][0] == iso(9)
    assert r["chart_hint"] == "line" and r["title"] and r["sql"]
    assert "read_columns" not in r
    set_day(13)
    r = clients["theo"].get("/data/query/01_payout_per_order_by_day").json()
    assert r["rows"][-1][0] == iso(13)


def test_unknown_query_is_404(clients):
    assert clients["theo"].get("/data/query/nope").status_code == 404
    assert clients["theo"].get("/data/query/..%2F..%2Fapp").status_code == 404


def test_admin_reads_headline_queries_but_has_no_layout(clients):
    assert clients["admin"].get("/data/query/01_payout_per_order_by_day").status_code == 200
    assert clients["admin"].get("/data/layout").status_code == 403
    assert clients["admin"].put("/data/layout", json={"widgets": []}).status_code == 403


def test_default_layouts(clients):
    from app.datatab.catalog import query_by_id
    for who in ("rina", "theo", "ishan", "dalia", "peter"):
        lay = clients[who].get("/data/layout").json()
        assert lay["is_default"] is True
        ids = [w["query_id"] for w in lay["widgets"]]
        assert ids and len(ids) == len(set(ids))
        for w in lay["widgets"]:
            assert w["chart"] in {"line", "bar", "table"} and w["hidden"] is False
        split = [i for i in ids if query_by_id(i).split]
        if who in SPLIT_ROLES:
            assert split, f"{who} has no split query by default"
            # Headline queries come first, then the split ones.
            assert ids[-len(split):] == split
        else:
            assert not split


def test_layout_saves_per_member_and_reset_restores_defaults(clients):
    theo = clients["theo"]
    default = theo.get("/data/layout").json()["widgets"]
    mine = [{"query_id": "11_refunds_by_reason", "chart": "table", "hidden": False},
            {**default[0], "chart": "bar"},
            {**default[1], "hidden": True}]
    r = theo.put("/data/layout", json={"widgets": mine})
    assert r.status_code == 200, r.text
    got = theo.get("/data/layout").json()
    assert got["is_default"] is False and got["widgets"] == mine
    # Someone else's layout is untouched.
    assert clients["dalia"].get("/data/layout").json()["is_default"] is True
    # Admin reset brings the defaults back.
    assert clients["admin"].post("/admin/reset").status_code == 200
    back = theo.get("/data/layout").json()
    assert back["is_default"] is True and back["widgets"] == default


@pytest.mark.parametrize("body, status", [
    ({"widgets": [{"query_id": "nope", "chart": "line", "hidden": False}]}, 400),
    ({"widgets": [{"query_id": "05_tickets_by_topic", "chart": "pie", "hidden": False}]}, 422),
    ({"widgets": [{"query_id": "05_tickets_by_topic", "chart": "line", "hidden": False}] * 2}, 400),
    ({"widgets": [{"query_id": "02_checkout_completion_by_app_version", "chart": "line",
                   "hidden": False}]}, 403),
    ({"widgets": [{"query_id": f"x{i}", "chart": "line", "hidden": False} for i in range(40)]}, 422),
])
def test_bad_layouts_are_refused(clients, body, status):
    r = clients["theo"].put("/data/layout", json=body)
    assert r.status_code == status, r.text
    assert clients["theo"].get("/data/layout").json()["is_default"] is True


def test_tech_may_save_a_split_query(clients):
    body = {"widgets": [{"query_id": "02_checkout_completion_by_app_version", "chart": "table",
                         "hidden": False}]}
    assert clients["ishan"].put("/data/layout", json=body).status_code == 200


# --- review fix round 1: implicit joins, fee group, size limits ------------

ORIGINAL_06 = """
SELECT (SELECT COUNT(*) FROM orders JOIN fee_policies USING (policy_id) WHERE policy_name = 'Split Fees') AS split_orders,
       (SELECT ROUND(SUM(buyer_fee), 2) FROM orders JOIN fee_policies USING (policy_id) WHERE policy_name = 'Split Fees') AS buyer_fees,
       (SELECT ROUND(SUM(seller_fee), 2) FROM orders JOIN fee_policies USING (policy_id) WHERE policy_name = 'Split Fees') AS seller_fees,
       (SELECT COUNT(*) FROM payouts WHERE payout_type = 'rebate') AS rebate_rows,
       (SELECT ROUND(SUM(net_amount), 2) FROM payouts WHERE payout_type = 'rebate') AS rebate_cost
"""

# Each reads a split column only through the join condition, which SQLite builds
# without asking the authorizer. Found in review on day 30.
IMPLICIT_JOINS = {
    "app_version": "SELECT k.app_version, count(*) FROM checkout_sessions JOIN (SELECT '4.0' AS app_version "
                   "UNION ALL SELECT '4.2') k USING (app_version) GROUP BY 1",
    "app_version_natural": "SELECT session_date, round(100.0*sum(completed)/count(*),1) FROM checkout_sessions "
                           "NATURAL JOIN (SELECT '4.2' AS app_version) GROUP BY 1",
    "platform": "SELECT count(*), sum(completed) FROM checkout_sessions JOIN (SELECT 'android' AS platform) "
                "USING (platform)",
    "events_platform": "SELECT count(*) FROM app_events JOIN (SELECT 'ios' AS platform) USING (platform)",
    "users_platform": "SELECT count(*) FROM users NATURAL JOIN (SELECT 'ios' AS platform)",
    "abandoned_step": "SELECT count(*) FROM checkout_sessions JOIN (SELECT 'payment' AS abandoned_step) "
                      "USING (abandoned_step)",
    "fee_group": "SELECT count(*) FROM users JOIN (SELECT 'B' AS fee_group) USING (fee_group)",
    "seller_tier": "SELECT count(*) FROM users JOIN (SELECT 'top' AS seller_tier) USING (seller_tier)",
    "error_code": "SELECT count(*) FROM app_events JOIN (SELECT 'cart_refresh_failed' AS error_code) "
                  "USING (error_code)",
    "policy_id": "SELECT count(*) FROM orders JOIN fee_policies USING (policy_id)",
    "natural_lower": "select count(*) from users natural join app_events",
    "using_mixed_case": "SELECT count(*) FROM users u JoIn checkout_sessions c UsInG (platform)",
}


@pytest.mark.parametrize("name", sorted(IMPLICIT_JOINS))
def test_natural_and_using_joins_are_refused(name):
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused, match="ON"):
        run_query(IMPLICIT_JOINS[name], 30)


def test_using_and_natural_in_strings_names_and_comments_are_fine():
    from app.datatab.runner import keywords, run_query
    sql = ("-- Did pausing help? Not NATURAL, not USING.\n/* using */\n"
           "SELECT 'using natural' AS \"using\", COUNT(*) AS n FROM orders")
    assert run_query(sql, 13)["rows"][0][0] == "using natural"
    assert "USING" not in keywords(sql) and "NATURAL" not in keywords(sql)
    assert keywords("SELECT a FROM t JOIN u USING (a)")[-2:] == ["USING", "A"]


def test_no_saved_query_uses_natural_or_using():
    from app.datatab.catalog import saved_queries
    from app.datatab.runner import keywords
    for q in saved_queries():
        assert not {"NATURAL", "USING"} & set(keywords(q.sql)), q.id


@pytest.mark.parametrize("sql", [
    # Completion by policy during the half pause: policies 3 and 4 are groups A and B.
    "SELECT p.policy_id, round(100.0*sum(c.completed)/count(*),1) FROM checkout_sessions c "
    "JOIN fee_policies p ON p.policy_id = c.policy_id "
    "WHERE c.session_date BETWEEN '2026-11-14' AND '2026-11-19' GROUP BY 1",
    "SELECT p.note, round(100.0*sum(c.completed)/count(*),1) FROM checkout_sessions c "
    "JOIN fee_policies p ON p.policy_id = c.policy_id "
    "WHERE c.session_date BETWEEN '2026-11-14' AND '2026-11-19' GROUP BY 1",
    "SELECT policy_id, count(*) FROM orders GROUP BY 1",
    "SELECT policy_id, count(*) FROM checkout_sessions GROUP BY 1",
])
def test_fee_group_by_policy_is_a_breakdown(sql):
    from app.datatab.catalog import is_split
    from app.datatab.runner import run_query
    result = run_query(sql, 30)
    assert result["rows"] and is_split(result["read_columns"])


def test_known_residue_buyer_fee_still_separates_the_groups():
    """Accepted and written down in docs/HANDOVER.md: buyer_fee > 0 tells Split Fees
    from Classic, so on days 14 to 19 it stands in for the fee group. Pinned here so
    a change either way is a decision, not an accident."""
    from app.datatab.catalog import is_split
    from app.datatab.runner import run_query
    result = run_query("SELECT buyer_fee > 0, round(100.0*sum(completed)/count(*),1) "
                       "FROM checkout_sessions WHERE session_date BETWEEN '2026-11-14' "
                       "AND '2026-11-19' GROUP BY 1", 30)
    assert result["rows"] == [[0, 56.1], [1, 46.0]]
    assert not is_split(result["read_columns"])
    handover = (REPO_ROOT / "docs" / "HANDOVER.md").read_text()
    for stand_in in ("buyer_fee > 0", "buyer_total - item_price", "seller_fee / item_price"):
        assert stand_in in handover


@pytest.mark.parametrize("day", (1, 9, 10, 13, 14, 19, 20, 30))
def test_query_06_stays_headline_with_the_same_numbers(day):
    from app.datatab.catalog import query_by_id
    from app.datatab.runner import day_connection, run_query
    q = query_by_id("06_fee_revenue_and_payouts")
    assert q.split is False
    with day_connection(day) as conn:
        before = [list(r) for r in conn.execute(ORIGINAL_06).fetchall()]
    # The renamed query shows 0, not empty, before there's anything paid outside sales.
    before = [r[:4] + [0 if r[4] is None else r[4]] for r in before]
    assert run_query(q.sql, day)["rows"] == before
    if day == 30:
        assert before == [[2840, 8702.55, 8885.1, 2692, 8076.0]]


@pytest.mark.parametrize("sql", [
    "SELECT length(printf('%0900000000d', 1))",
    "SELECT length(printf('%.*c', 200000000, 'x'))",
    "SELECT printf('%.*c', 1000000, 'x') FROM orders",
    "SELECT length(replace(printf('%.*c', 100000, 'x'), 'x', printf('%.*c', 5000, 'y')))",
    "SELECT length(group_concat(order_id || printf('%.*c', 1000, 'x'))) FROM orders",
])
def test_huge_values_are_refused_fast(sql):
    from app.datatab.runner import QueryRefused, run_query
    start = time.monotonic()
    with pytest.raises(QueryRefused, match="too big"):
        run_query(sql, 30)
    assert time.monotonic() - start < 1


def test_results_stop_at_two_megabytes():
    from app.datatab.runner import MAX_RESULT_BYTES, run_query
    result = run_query("SELECT printf('%.*c', 90000, 'x') AS big FROM orders", 30)
    assert result["truncated"] is True
    assert 0 < len(result["rows"]) < 500
    assert sum(len(r[0]) for r in result["rows"]) <= MAX_RESULT_BYTES


def test_sqlite_limits_bound_the_parse():
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused):
        run_query("SELECT 1" + " " * 20_001, 13)
    with pytest.raises(QueryRefused, match="depth"):
        run_query("SELECT " + "abs(" * 150 + "1" + ")" * 150, 13)
    with pytest.raises(QueryRefused):
        run_query(" UNION ALL ".join(["SELECT 1"] * 60), 13)


@pytest.mark.parametrize("sql", ["EXPLAIN SELECT 1", "EXPLAIN QUERY PLAN SELECT * FROM orders",
                                 "  explain query plan select 1", "/* x */ EXPLAIN SELECT 1"])
def test_explain_is_refused(sql):
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused, match="EXPLAIN"):
        run_query(sql, 13)


def test_ctes_built_from_values_can_be_read():
    from app.datatab.runner import run_query
    result = run_query("WITH a(x) AS (VALUES (1), (2)) SELECT count(*) FROM a a1, a a2", 13)
    assert result["rows"] == [[4]] and result["read_columns"] == set()
    mixed = run_query("WITH d(day) AS (VALUES ('2026-11-12'), ('2026-11-13')) "
                      "SELECT d.day, count(o.order_id) FROM d LEFT JOIN orders o "
                      "ON o.order_date = d.day GROUP BY 1 ORDER BY 1", 13)
    assert [r[0] for r in mixed["rows"]] == ["2026-11-12", "2026-11-13"]
    assert ("orders", "order_date") in mixed["read_columns"]


def test_refusals_never_name_the_attached_file():
    from app.datatab.runner import QueryError, run_query
    for sql in ("SELECT nope FROM orders", "SELECT * FROM orders o JOIN users u ON u.x = o.y",
                "SELECT orders.nope FROM orders", "SELECT * FROM nosuch.orders"):
        with pytest.raises(QueryError) as error:
            run_query(sql, 13)
        assert "src_" not in str(error.value)


def test_a_policy_end_date_shows_from_the_day_after():
    from app.datatab.runner import run_query
    sql = "SELECT ends_on FROM fee_policies WHERE policy_id = 1"
    assert run_query(sql, 9)["rows"] == [[None]]
    assert run_query(sql, 10)["rows"] == [["2026-11-09"]]


def test_seller_tier_carries_a_whole_month_note(clients):
    users = next(t for t in clients["ishan"].get("/data/catalog").json()["tables"]
                 if t["name"] == "users")
    tier = next(c for c in users["columns"] if c["name"] == "seller_tier")
    assert "whole month" in tier["description"]


# --- review fix round 2: columns, the CTE allowance, real bytes ----------

def test_result_columns_are_capped_at_64():
    import tracemalloc
    from app.datatab.runner import QueryRefused, run_query
    wide = "WITH b(v) AS (SELECT printf('%.*c', 99000, 'x')) SELECT {} FROM b"
    tracemalloc.start()
    try:
        with pytest.raises(QueryRefused, match="too many columns"):
            run_query(wide.format(", ".join(["v"] * 1990)), 30)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 20_000_000, f"peak Python heap {peak / 1e6:.0f} MB"
    with pytest.raises(QueryRefused):
        run_query(wide.format(", ".join(["v"] * 65)), 30)
    assert len(run_query("SELECT " + ", ".join(["1"] * 64), 30)["columns"]) == 64
    # The widest view still reads whole.
    assert len(run_query("SELECT * FROM orders LIMIT 1", 30)["columns"]) == 16


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM sqlite_master",
    "SELECT count(*) FROM sqlite_temp_master",
    "SELECT count(*) FROM temp.sqlite_schema",
    "SELECT count(*) FROM json_each('[1,2,3]')",
    "SELECT count(*) FROM json_tree('[1,2,3]')",
    "SELECT count(*) FROM users u, json_each('[\"ios\"]')",
    "SELECT count(*) FROM bytecode('SELECT 1')",
    "SELECT count(*) FROM bytecode('SELECT count(*) FROM users NATURAL JOIN app_events')",
    "SELECT count(*) FROM tables_used('SELECT 1')",
    "SELECT count(*) FROM pragma_database_list",
    "SELECT count(*) FROM pragma_module_list",
    "SELECT count(*) FROM pragma_function_list",
    "SELECT count(*) FROM pragma_table_info('orders')",
    "SELECT EXISTS (SELECT 1 FROM pragma_table_info('orders'))",
    "SELECT count(*) FROM dbstat",
])
def test_table_functions_and_schema_tables_never_pass_as_a_cte(sql):
    from app.datatab.runner import QueryRefused, run_query
    with pytest.raises(QueryRefused):
        run_query(sql, 30)


def test_real_ctes_still_pass():
    from app.datatab.runner import run_query
    assert run_query("WITH k(v) AS (VALUES ('4.2')) SELECT count(*) FROM k", 30)["rows"] == [[1]]
    assert run_query("WITH temp AS (SELECT 1 AS a) SELECT * FROM temp", 30)["rows"] == [[1]]
    assert run_query("WITH x AS (SELECT 1 AS a UNION ALL SELECT 2) SELECT sum(a) FROM x", 30)["rows"] == [[3]]


def test_the_byte_cap_counts_utf8_bytes():
    from app.datatab.runner import MAX_RESULT_BYTES, run_query
    result = run_query("SELECT printf('%.*c', 24000, '\U0001F600') AS e FROM orders", 30)
    assert result["truncated"] is True
    real = sum(len(r[0].encode()) for r in result["rows"])
    assert 0 < real <= MAX_RESULT_BYTES
    assert len(result["rows"]) <= MAX_RESULT_BYTES // (24000 * 4) + 1


# --- review fix: no later events in the catalog ---------------------------

_LATER = re.compile(r"\b(?:Nov(?:ember)?\s+(\d{1,2})|2026-11-(\d{2}))\b")


@pytest.mark.parametrize("day", range(1, 31))
def test_catalog_tables_name_no_date_after_the_story_day(day):
    from app.datatab.catalog import tables
    text = json.dumps(tables("tech", day))
    late = [m.group(0) for m in _LATER.finditer(text) if int(m.group(1) or m.group(2)) > day]
    assert not late, late


@pytest.mark.parametrize("day", [9, 13, 19])
def test_catalog_tables_before_the_pause_ends_say_nothing_of_it_or_rebates(day):
    from app.datatab.catalog import tables
    text = json.dumps(tables("tech", day)).lower()
    for word in ("rebate", "paused", "batch"):
        assert word not in text, word


def test_catalog_notes_come_back_once_true(clients):
    set_day(20)
    by_name = {t["name"]: t for t in clients["ishan"].get("/data/catalog").json()["tables"]}
    assert "Nov 20 batch" in by_name["payouts"]["about"]
    fee_group = next(c for c in by_name["users"]["columns"] if c["name"] == "fee_group")
    assert "B was paused Nov 14 to 19" in fee_group["description"]
    set_day(9)
    by_name = {t["name"]: t for t in clients["ishan"].get("/data/catalog").json()["tables"]}
    assert by_name["payouts"]["about"] == "Money owed to sellers. One sale row per order."



# --- review fix round 2: saved queries appear from their story day -------

AVAILABLE_FROM = {"02_checkout_completion_by_app_version": 8, "03_paused_versus_live_group": 14,
                  "04_where_buyers_quit": 13, "07_break_alert": 9,
                  "09_did_sellers_lower_prices": 10}
ROLES = {"rina": "ceo", "theo": "product", "ishan": "tech", "dalia": "marketing",
         "peter": "finance"}


def _names_nothing_later(text, day):
    late = [m.group(0) for m in _LATER.finditer(text) if int(m.group(1) or m.group(2)) > day]
    assert not late, late


def test_each_saved_query_says_its_first_day():
    from app.datatab.catalog import saved_queries
    assert {q.id: q.available_from for q in saved_queries() if q.available_from > 1} \
        == AVAILABLE_FROM


@pytest.mark.parametrize("day", range(1, 31))
def test_no_offered_query_names_a_later_date(day):
    from app.datatab.catalog import catalog
    _names_nothing_later(json.dumps(catalog("tech", day)), day)


def test_day_9_catalog_and_layouts_name_nothing_later(clients):
    set_day(9)
    for who in ROLES:
        cat = clients[who].get("/data/catalog").json()
        lay = clients[who].get("/data/layout").json()
        for text in (json.dumps(cat), json.dumps(lay)):
            _names_nothing_later(text, 9)
            assert "rebate" not in text.lower() and "paus" not in text.lower()
        for w in lay["widgets"]:
            assert clients[who].get(f"/data/query/{w['query_id']}").status_code == 200


def test_query_03_appears_from_day_14_for_tech_and_finance(clients):
    query = "03_paused_versus_live_group"
    for day, shown in ((13, False), (14, True), (9, False)):
        set_day(day)
        for who in ("ishan", "peter"):
            ids = [q["id"] for q in clients[who].get("/data/catalog").json()["queries"]]
            assert (query in ids) is shown, (who, day)
            status = clients[who].get(f"/data/query/{query}").status_code
            assert status == (200 if shown else 404), (who, day)
        layout = [w["query_id"] for w in clients["peter"].get("/data/layout").json()["widgets"]]
        assert (query in layout) is shown, day      # Peter's default has it
    for who in ("rina", "theo", "dalia"):
        set_day(14)
        assert query not in [q["id"] for q in clients[who].get("/data/catalog").json()["queries"]]


def test_moving_back_hides_a_widget_without_losing_it(clients):
    peter = clients["peter"]
    set_day(14)
    mine = [{"query_id": "03_paused_versus_live_group", "chart": "table", "hidden": False},
            {"query_id": "11_refunds_by_reason", "chart": "bar", "hidden": False}]
    assert peter.put("/data/layout", json={"widgets": mine}).json()["widgets"] == mine
    set_day(9)
    assert peter.get("/data/layout").json()["widgets"] == mine[1:]
    # Saving on day 9 (say, a chart switch) keeps the hidden-by-day widget.
    switched = [{**mine[1], "chart": "table"}]
    assert peter.put("/data/layout", json={"widgets": switched}).json()["widgets"] == switched
    set_day(14)
    got = peter.get("/data/layout").json()["widgets"]
    assert got == switched + [mine[0]]


def test_saving_on_an_early_day_keeps_later_defaults(clients):
    peter = clients["peter"]
    set_day(9)
    shown = peter.get("/data/layout").json()["widgets"]
    assert "03_paused_versus_live_group" not in [w["query_id"] for w in shown]
    assert peter.put("/data/layout", json={"widgets": shown}).status_code == 200
    set_day(14)
    ids = [w["query_id"] for w in peter.get("/data/layout").json()["widgets"]]
    assert ids[-1] == "03_paused_versus_live_group"


def test_a_widget_not_yet_available_is_skipped_not_refused(clients):
    set_day(9)
    body = {"widgets": [{"query_id": "04_where_buyers_quit", "chart": "bar", "hidden": False}]}
    r = clients["ishan"].put("/data/layout", json=body)
    assert r.status_code == 200 and r.json()["widgets"] == []
    set_day(13)
    assert clients["ishan"].get("/data/layout").json()["widgets"] == body["widgets"]


def test_query_04_follows_the_story_day():
    from app.datatab.catalog import query_by_id
    from app.datatab.runner import run_query
    sql = query_by_id("04_where_buyers_quit").sql
    for day in (13, 16):
        periods = {r[0] for r in run_query(sql, day)["rows"]}
        assert periods == {"Baseline Nov 3-9", f"Nov {day}"}


PRESUMPTIVE = ("break", "broke", "leaving", "beyond", "rebate", "paus", "cut")


def test_saved_query_titles_and_comments_name_no_later_event():
    """A saved query's title and comment lines describe what's measured. None
    uses a word that presumes a later event (a break, a pause, a rebate, sellers
    leaving), since the query is offered from an earlier day."""
    from app.datatab.catalog import saved_queries
    for q in saved_queries():
        text = " ".join(line[2:] for line in q.sql.splitlines() if line.startswith("--")).lower()
        bad = [w for w in PRESUMPTIVE if w in text]
        assert not bad, f"{q.id} says {bad} in its title or comments"
