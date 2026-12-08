"""Run one read-only SELECT against the Refoldly database as it stood on a story day.

How a query is fenced in:

- The file (prebuilt/refoldly.sqlite, Synthetic) is attached read-only to an
  empty in-memory database under a random schema name that changes on every
  connection, so SQL can't name the base tables.
- TEMP views with the base tables' names sit in front of it. Each keeps only
  rows dated on or before the story day by that table's own date column, and
  blanks any later timestamp in the rows it keeps. Unqualified table names
  resolve to the temp schema first, so every query, saved or written by a
  model, sees the day-filtered views.
- The end-of-month status columns are recomputed from their timestamps as of
  the story day (order_status, listing status, ticket status). Payout status
  can't be dated (a reversal has no timestamp), so the payouts view leaves it out.
- An authorizer allows SELECT, reads of the views, and an allowlist of plain
  functions. Writes, ATTACH, PRAGMA, sqlite_master, recursive CTEs, the
  attached base tables and anything else are refused. Every (table, column)
  read through a view is recorded, so callers can tell a split query.
- NATURAL and USING joins are refused: SQLite builds their join condition
  without asking the authorizer, so they'd read a column the log never sees.
  EXPLAIN is refused too (its output names the attached file).
- One statement only, a 5 second limit (progress handler), a 500-row cap,
  2 MB of result (UTF-8 bytes), 64 result columns, and SQLite length limits
  (100 KB per value, 20 KB of SQL).

No model call here: this module only runs SQL it's handed.
"""

import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

from app.metrics.series import check_day, database_path, iso

TIMEOUT_S = 5.0
MAX_ROWS = 500
MAX_RESULT_BYTES = 2_000_000   # rows past this are dropped and the result is truncated
PROGRESS_EVERY = 2000      # SQLite VM steps between time checks

# SQLite's own limits while a query runs. LENGTH caps any one string or blob, so
# printf() and replace() can't build a huge value; the rest bound the parse.
LIMITS = {
    sqlite3.SQLITE_LIMIT_LENGTH: 100_000,
    sqlite3.SQLITE_LIMIT_SQL_LENGTH: 20_000,
    sqlite3.SQLITE_LIMIT_EXPR_DEPTH: 100,
    sqlite3.SQLITE_LIMIT_COMPOUND_SELECT: 50,
    sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH: 200,
    # Result columns (and GROUP BY or ORDER BY terms). The widest view has 16.
    sqlite3.SQLITE_LIMIT_COLUMN: 64,
}

# Names SQLite answers itself when there's no table: schema tables, pragma and
# JSON table functions, bytecode(), tables_used(), dbstat, fts. A read with no
# schema is allowed only for a CTE, so these names never pass as one. The
# build's own module list is added per connection, in case it has more.
_NOT_A_CTE = re.compile(r"^(sqlite_|pragma_|json|fts|rtree|dbstat$|bytecode$|tables_used$|"
                        r"generate_series$|carray$|completion$|sqlite_stmt$)", re.I)


class QueryError(Exception):
    """A query that didn't produce a result. str(error) says why, in plain words."""


class QueryRefused(QueryError):
    """Not allowed (a write, a pragma, an unknown table, two statements) or not valid SQL."""


class QueryTimeout(QueryError):
    """Ran past the time limit."""


# --- the day views -------------------------------------------------------
# table -> (column expressions, WHERE clause). {d} is the story day's date.
# `_upto(col)` keeps a timestamp only if it falls on or before the story day.

def _upto(col: str) -> str:
    return f"CASE WHEN date({col}) <= '{{d}}' THEN {col} END AS {col}"


VIEWS: dict[str, tuple[list[str], str]] = {
    "fee_policies": (
        ["policy_id", "policy_name", "seller_fee_pct", "buyer_fee_pct", "buyer_fee_flat",
         "applies_to_group", "starts_on",
         # An end date isn't shown until the day after it: on its last day the
         # policy is still in force, and its end wasn't known in advance.
         "CASE WHEN ends_on < '{d}' THEN ends_on END AS ends_on", "note"],
        "starts_on <= '{d}'"),
    "users": (
        ["user_id", "signup_date", "state", "acquisition_channel", "is_buyer", "is_seller",
         "seller_tier", "fee_group", "platform"],
        "signup_date <= '{d}'"),
    "listings": (
        ["listing_id", "seller_id", "category", "item_condition", "original_list_price",
         # A price cut after the story day hadn't happened yet.
         "CASE WHEN date(repriced_at) > '{d}' THEN original_list_price ELSE list_price END "
         "AS list_price",
         "listed_at", _upto("repriced_at"),
         "CASE WHEN date(sold_at) <= '{d}' THEN 'sold' WHEN date(delisted_at) <= '{d}' "
         "THEN 'delisted' ELSE 'active' END AS status",
         _upto("sold_at"), _upto("delisted_at")],
        "date(listed_at) <= '{d}'"),
    "checkout_sessions": (
        ["session_id", "buyer_id", "listing_id", "policy_id", "started_at", "session_date",
         "app_version", "platform", "item_price", "buyer_fee",
         "CASE WHEN date(completed_at) > '{d}' THEN 0 ELSE completed END AS completed",
         _upto("completed_at"), "abandoned_step"],
        "session_date <= '{d}'"),
    "orders": (
        ["order_id", "session_id", "buyer_id", "seller_id", "listing_id", "policy_id",
         "ordered_at", "order_date", "item_price", "buyer_fee", "seller_fee", "buyer_total",
         "CASE WHEN date(refunded_at) <= '{d}' THEN 'refunded' ELSE 'complete' END "
         "AS order_status",
         "CASE WHEN date(refunded_at) > '{d}' THEN 0 ELSE refund_amount END AS refund_amount",
         _upto("refunded_at"),
         "CASE WHEN date(refunded_at) <= '{d}' THEN refund_reason END AS refund_reason"],
        "order_date <= '{d}'"),
    "payouts": (
        ["payout_id", "order_id", "seller_id", "payout_type", "gross_amount", "seller_fee",
         "net_amount", "created_at", _upto("paid_at")],
        "date(created_at) <= '{d}'"),
    "support_tickets": (
        ["ticket_id", "user_id", "order_id", "topic", "channel", "opened_at", "opened_date",
         _upto("first_response_at"), _upto("solved_at"),
         "CASE WHEN date(solved_at) <= '{d}' THEN 'solved' ELSE 'open' END AS status",
         "CASE WHEN date(solved_at) <= '{d}' THEN csat END AS csat"],
        "opened_date <= '{d}'"),
    "app_events": (
        ["event_id", "event_at", "event_date", "event_type", "app_version", "platform",
         "error_code", "event_count", "rating_value", "avg_load_ms"],
        "event_date <= '{d}'"),
}

HIDDEN_COLUMNS = {("payouts", "status")}


def view_columns(table: str) -> list[str]:
    """The column names a query sees in `table`'s day view."""
    return [re.split(r"\s+AS\s+", expr)[-1].strip() for expr in VIEWS[table][0]]


def _create_views(conn: sqlite3.Connection, schema: str, day: int) -> None:
    d = iso(day)
    for table, (columns, where) in VIEWS.items():
        cols = ", ".join(c.format(d=d) for c in columns)
        conn.execute(f'CREATE TEMP VIEW {table} AS SELECT {cols} FROM "{schema}".{table} '
                     f"WHERE {where.format(d=d)}")


@contextmanager
def day_connection(day: int):
    """A connection whose table names are the day views. Trusted code only: no
    authorizer, no limits. run_query() adds those."""
    check_day(day)
    schema = "src_" + secrets.token_hex(8)
    conn = sqlite3.connect("file::memory:", uri=True)
    try:
        uri = f"{database_path().resolve().as_uri()}?mode=ro"
        conn.execute("ATTACH DATABASE ? AS " + schema, (uri,))
        _create_views(conn, schema, day)
        conn.execute("PRAGMA query_only = 1")
        yield conn
    finally:
        conn.close()


# --- the authorizer ------------------------------------------------------

# Plain, deterministic functions: aggregates, dates, rounding, text and case math.
ALLOWED_FUNCTIONS = frozenset("""
    count sum total avg min max group_concat string_agg
    round abs coalesce ifnull nullif iif ceil ceiling floor sign
    date time datetime julianday strftime unixepoch
    substr substring lower upper length trim ltrim rtrim replace instr printf format
    like glob typeof cast
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value
    nth_value
""".split())


class _Guard:
    """The authorizer callback. Records reads and the first thing it refused."""

    def __init__(self, schema: str, modules: frozenset[str] = frozenset()):
        self.schema = schema
        self.modules = modules
        self.read: set[tuple[str, str]] = set()
        self.refused: str | None = None

    def _deny(self, why: str) -> int:
        if self.refused is None:
            self.refused = why
        return sqlite3.SQLITE_DENY

    def __call__(self, action, arg1, arg2, db_name, source):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if db_name == "temp" and arg1 in VIEWS:
                self.read.add((arg1, arg2))
                return sqlite3.SQLITE_OK
            # A view reading its own base table.
            if db_name == self.schema and source in VIEWS and arg1 == source:
                return sqlite3.SQLITE_OK
            # A CTE built from VALUES: no schema and no column, so no stored data.
            # Table functions and schema tables arrive the same way, so the name decides.
            if db_name is None and arg2 == "" and arg1 \
                    and not _NOT_A_CTE.match(arg1) and arg1.lower() not in self.modules:
                return sqlite3.SQLITE_OK
            return self._deny(f"reading {arg1} isn't allowed")
        if action == sqlite3.SQLITE_FUNCTION:
            if (arg2 or "").lower() in ALLOWED_FUNCTIONS:
                return sqlite3.SQLITE_OK
            return self._deny(f"the function {arg2}() isn't allowed")
        if action == sqlite3.SQLITE_RECURSIVE:
            return self._deny("recursive queries aren't allowed")
        return self._deny("only SELECT is allowed")


# --- what the SQL says, outside strings, quoted names and comments ------

_TOKEN = re.compile(r"""
      '(?:[^']|'')*'?            # a string (unterminated runs to the end)
    | "(?:[^"]|"")*"?            # a quoted name
    | `(?:[^`]|``)*`?
    | \[[^\]]*\]?
    | --[^\n]*                   # a line comment
    | /\*.*?(?:\*/|\Z)          # a block comment (unterminated runs to the end)
    | (?P<word>[A-Za-z_\u0080-\uffff][A-Za-z0-9_$\u0080-\uffff]*)
""", re.S | re.X)


def keywords(sql: str) -> list[str]:
    """The bare words of `sql`, upper-cased, in order. Strings, quoted names and
    comments are skipped, so 'using' in a literal or "pausing" in a comment don't count."""
    return [m.group("word").upper() for m in _TOKEN.finditer(sql) if m.group("word")]


def _check_words(sql: str) -> None:
    words = keywords(sql)
    if words and words[0] == "EXPLAIN":
        raise QueryRefused("Refused: EXPLAIN isn't allowed.")
    if "NATURAL" in words or "USING" in words:
        raise QueryRefused("Refused: write joins with ON. NATURAL and USING joins aren't allowed.")


def _row_bytes(row) -> int:
    """Real bytes: text as UTF-8 (an emoji is 4), blobs as they are, numbers as 8."""
    return sum(len(v.encode()) if isinstance(v, str) else len(v) if isinstance(v, bytes) else 8
               for v in row)


# --- running a query -----------------------------------------------------

def run_query(sql: str, day: int, *, timeout_s: float = TIMEOUT_S,
              max_rows: int = MAX_ROWS) -> dict:
    """Run one SELECT against the database as of story day `day`.

    Returns {columns, rows, read_columns, chart_hint, truncated}: rows are
    lists, at most `max_rows`; read_columns is the set of (table, column)
    read through the day views; chart_hint is line, bar or table.

    Raises ValueError for a day outside 1 to 30, QueryRefused for anything
    the guard refuses or SQLite can't run, QueryTimeout past `timeout_s`.
    """
    check_day(day)
    if not isinstance(sql, str) or not sql.strip():
        raise QueryRefused("There's no SQL to run.")
    with day_connection(day) as conn:
        schema = next(r[1] for r in conn.execute("PRAGMA database_list")
                      if r[1] not in ("main", "temp"))
        # The name is random, but a CTE named like a view could pass for the
        # view if SQL ever named it, so naming it at all is refused.
        if schema.lower() in sql.lower():
            raise QueryRefused("Refused: only the day views can be read.")
        _check_words(sql)
        for limit, value in LIMITS.items():
            conn.setlimit(limit, value)
        modules = frozenset(r[0].lower() for r in conn.execute("SELECT name FROM pragma_module_list"))
        guard = _Guard(schema, modules)
        deadline = time.monotonic() + timeout_s
        timed_out = []

        def progress():
            if time.monotonic() > deadline:
                timed_out.append(True)
                return 1
            return 0

        conn.set_authorizer(guard)
        conn.set_progress_handler(progress, PROGRESS_EVERY)
        try:
            cur = conn.execute(sql)
            if cur.description is None:
                raise QueryRefused("Only SELECT is allowed.")
            columns = [d[0] for d in cur.description]
            rows, size, truncated = [], 0, False
            for row in cur:
                size += _row_bytes(row)
                if len(rows) == max_rows or size > MAX_RESULT_BYTES:
                    truncated = True
                    break
                rows.append(list(row))
        except (sqlite3.ProgrammingError, sqlite3.Warning) as error:
            if "one statement" in str(error):
                raise QueryRefused("Only one statement at a time.") from None
            raise QueryRefused(f"The SQL didn't run: {_clean(error, schema)}") from None
        except sqlite3.DatabaseError as error:
            if timed_out:
                raise QueryTimeout(f"The query ran past {timeout_s:g} seconds.") from None
            if guard.refused:
                raise QueryRefused(f"Refused: {guard.refused}.") from None
            raise QueryRefused(f"The SQL didn't run: {_clean(error, schema)}") from None
        finally:
            conn.set_progress_handler(None, 0)
            conn.set_authorizer(None)
    return {"columns": columns, "rows": rows, "read_columns": set(guard.read),
            "chart_hint": chart_hint(columns, rows), "truncated": truncated}


def _clean(error: Exception, schema: str) -> str:
    """SQLite's message without the attached file's random name."""
    return re.sub(re.escape(schema) + r"\.?", "", str(error), flags=re.I)


# --- chart hints ---------------------------------------------------------

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def column_kinds(rows: list[list]) -> list[str]:
    """date, number or text for each column, from the values (empty columns are text)."""
    if not rows:
        return []
    kinds = []
    for i in range(len(rows[0])):
        values = [r[i] for r in rows if r[i] is not None]
        if not values:
            kinds.append("text")
        elif all(isinstance(v, str) and _DATE.match(v) for v in values):
            kinds.append("date")
        elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            kinds.append("number")
        else:
            kinds.append("text")
    return kinds


def chart_hint(columns: list[str], rows: list[list]) -> str:
    """line when the first column is a day and there's a number to plot, bar when
    it's a category, table otherwise."""
    kinds = column_kinds(rows)
    if not kinds or "number" not in kinds[1:]:
        return "table"
    if kinds[0] == "date":
        return "line"
    if kinds[0] == "text":
        return "bar"
    return "table"
