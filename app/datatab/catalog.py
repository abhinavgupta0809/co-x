"""What the Data tab offers: the 8 tables and the 11 saved queries (Synthetic).

Each saved query and each column is either `split` (a breakdown by app
version, platform, checkout step, fee group or segment) or `headline`. Split
items are only for roles tech and finance; everyone else, admin included,
never sees them. A query is split when it reads any split column, which the
runner's authorizer records, so the classification can't drift from the SQL.
"""

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.datatab.runner import (
    HIDDEN_COLUMNS, VIEWS, column_kinds, day_connection, run_query, view_columns,
)
from app.metrics.series import LAST_DAY, REPO_ROOT, check_day, connect, database_path, day_of

SPLIT_ROLES = frozenset({"tech", "finance"})

# Breakdown columns. Platform, app version, checkout step (abandoned_step) and
# fee group are the ones the brief names. Fee group is more than
# users.fee_group and fee_policies.applies_to_group: during the half pause
# (Nov 14 to 19) policies 3 and 4 are groups A and B, so every policy_id and
# the policy note count too. Segment-like: seller_tier (seller segment).
# error_code is a breakdown too: errors by type point at the 4.2 screen.
# Known residue: buyer_fee > 0 still tells Split Fees from Classic, so on
# days 14 to 19 it stands in for the group. Accepted (docs/HANDOVER.md).
SPLIT_COLUMNS = frozenset({
    ("checkout_sessions", "app_version"), ("checkout_sessions", "platform"),
    ("checkout_sessions", "abandoned_step"), ("checkout_sessions", "policy_id"),
    ("app_events", "app_version"), ("app_events", "platform"), ("app_events", "error_code"),
    ("users", "platform"), ("users", "fee_group"), ("users", "seller_tier"),
    ("fee_policies", "applies_to_group"), ("fee_policies", "policy_id"), ("fee_policies", "note"),
    ("orders", "policy_id"),
})

# What a column means on the story day, where SCHEMA.md describes the end of the month.
AS_OF_DAY = {
    ("orders", "order_status"): "State on the story day, worked out from refunded_at",
    ("listings", "status"): "State on the story day, worked out from sold_at and delisted_at",
    ("listings", "list_price"): "Asking price on the story day, dollars",
    ("support_tickets", "status"): "State on the story day, worked out from solved_at",
    ("support_tickets", "csat"): "Score from 1 to 5, once solved",
    ("fee_policies", "ends_on"): "Last day in force, shown from the day after; empty while in force",
    ("users", "seller_tier"): "Seller size, empty for non-sellers. May reflect the whole "
                              "month's listing volume, not just up to the story day",
}

# Which numeric column a chart draws first, where it isn't the first one.
PLOT_Y = {
    "01_payout_per_order_by_day": "payout_per_order",
    "02_checkout_completion_by_app_version": "completion_pct",
    "03_paused_versus_live_group": "completion_pct",
    "07_break_alert": "completion_pct",
    "11_refunds_by_reason": "dollars",
}

# Each role's default widgets: its headline queries first, then (tech and
# finance only) its split ones.
DEFAULT_QUERIES = {
    "ceo": ("07_break_alert", "10_visits_errors_rating_by_day", "06_fee_revenue_and_payouts"),
    "product": ("07_break_alert", "09_did_sellers_lower_prices", "05_tickets_by_topic"),
    "tech": ("10_visits_errors_rating_by_day", "07_break_alert",
             "02_checkout_completion_by_app_version", "04_where_buyers_quit"),
    "marketing": ("10_visits_errors_rating_by_day", "08_listings_pulled_by_day",
                  "05_tickets_by_topic"),
    # 02 keeps a breakdown on Peter's page before the half pause (03) starts on day 14.
    "finance": ("01_payout_per_order_by_day", "06_fee_revenue_and_payouts",
                "11_refunds_by_reason", "02_checkout_completion_by_app_version",
                "03_paused_versus_live_group"),
}


def can_see_splits(role: str) -> bool:
    return role in SPLIT_ROLES


def is_split(read_columns) -> bool:
    return bool(set(read_columns) & SPLIT_COLUMNS)


def _demo_dir() -> Path:
    return Path(os.getenv("COX_DEMO_DATA", str(REPO_ROOT / "demo_data" / "refoldly")))


@dataclass(frozen=True)
class SavedQuery:
    id: str
    title: str
    sql: str
    split: bool
    chart_hint: str    # from a run on the last day, when every query has rows
    y: str | None      # the numeric column a chart draws first
    available_from: int = 1   # first story day it's offered (its title or dates name that day)

    def available(self, day: int) -> bool:
        return day >= self.available_from


def _title(sql: str, fallback: str) -> str:
    m = re.search(r"^--\s*Question:\s*(.+)$", sql, re.M)
    return m.group(1).strip() if m else fallback.replace("_", " ")


def _available_from(sql: str) -> int:
    """The query file's "-- Available from story day: N" line, else day 1. A
    query whose title or dates name a later event isn't offered before it."""
    m = re.search(r"^--\s*Available from story day:\s*(\d+)\s*$", sql, re.M)
    return int(m.group(1)) if m else 1


@lru_cache(maxsize=None)
def _saved(folder: str, db: str) -> tuple[SavedQuery, ...]:
    out = []
    for path in sorted(Path(folder).glob("*.sql")):
        sql = path.read_text().strip()
        result = run_query(sql, LAST_DAY)
        out.append(SavedQuery(id=path.stem, title=_title(sql, path.stem), sql=sql,
                              split=is_split(result["read_columns"]),
                              chart_hint=result["chart_hint"], y=PLOT_Y.get(path.stem),
                              available_from=_available_from(sql)))
    return tuple(out)


def saved_queries() -> tuple[SavedQuery, ...]:
    return _saved(str(_demo_dir() / "queries"), str(database_path()))


def query_by_id(query_id: str) -> SavedQuery | None:
    return next((q for q in saved_queries() if q.id == query_id), None)


def visible_queries(role: str, day: int) -> list[SavedQuery]:
    """What `role` may see on story day `day`: no split ones unless tech or
    finance, and none before its available_from day."""
    splits = can_see_splits(role)
    return [q for q in saved_queries() if (splits or not q.split) and q.available(day)]


@lru_cache(maxsize=None)
def _run_saved(query_id: str, day: int, db: str) -> dict:
    return run_query(query_by_id(query_id).sql, day)


def run_saved(query: SavedQuery, day: int) -> dict:
    """A saved query's result on `day`, without read_columns. Cached: the data never changes."""
    result = _run_saved(query.id, check_day(day), str(database_path()))
    return {
        "id": query.id, "title": query.title, "sql": query.sql, "split": query.split,
        "day": day, "columns": result["columns"], "rows": result["rows"],
        "kinds": column_kinds(result["rows"]), "chart_hint": result["chart_hint"],
        "default_chart": query.chart_hint, "y": query.y, "truncated": result["truncated"],
    }


# --- tables --------------------------------------------------------------

# SCHEMA.md describes the whole month, so a few of its notes name things that
# happen later: the half pause (Nov 14 to 19) and the rebate payouts (from Nov
# 20). Each is (event, what to say before it). The event's day comes from the
# data, so the full note shows from the day it's true.
LATER_NOTES = {
    ("users", "fee_group"): ("half_pause_over", "Buyer group for fee tests"),
    ("payouts", None): ("rebates", "Money owed to sellers. One sale row per order."),
    ("payouts", "payout_type"): ("rebates", "Use sale for payout per order"),
    ("payouts", "gross_amount"): ("rebates", "Item price"),
    ("metric", "Seller payout per order"): (
        "rebates", "AVG(payouts.net_amount) where payout_type = 'sale', by orders.order_date. "
                   "Refunds don't change it."),
    ("metric", "Fee revenue"): (
        "rebates", "SUM(orders.buyer_fee + orders.seller_fee) by order_date, before refunds"),
}

# Allowed-values text kept as written when there are too many values to list.
_SAFE_VALUES = re.compile(r"^(\w+ style|two letters|unique)$")
MAX_LISTED = 12
_LATER_DATE = re.compile(r"\b(?:Nov(?:ember)?\s+(\d{1,2})|2026-11-(\d{2}))\b")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_row(cells: list[str]) -> bool:
    return bool(cells) and cells[0] not in ("", "Column", "Metric") and not set(cells[0]) <= {"-"}


@lru_cache(maxsize=None)
def _parse_schema(path: str) -> dict:
    """{"tables": {table: {"about", "columns": {name: (type, key, description,
    allowed)}}}, "metrics": [(name, definition)]} from SCHEMA.md, as written."""
    tables, metrics, section = {}, [], None
    for line in Path(path).read_text().splitlines():
        heading = re.match(r"^## (.+)$", line)
        if heading:
            name = heading.group(1).strip()
            section = name if name in VIEWS else "metrics" if name.startswith("How the main") \
                else None
            if section in VIEWS:
                tables[section] = {"about": "", "columns": {}}
            continue
        if section == "metrics" and line.startswith("|"):
            cells = _cells(line)
            if len(cells) >= 2 and _is_row(cells):
                metrics.append((cells[0], cells[1]))
        elif section in VIEWS:
            if line.startswith("|"):
                cells = _cells(line)
                if len(cells) >= 5 and _is_row(cells):
                    tables[section]["columns"][cells[0]] = tuple(cells[1:5])
            elif line.strip() and not tables[section]["about"]:
                # Drop the whole-month row count; the catalog gives the count on the story day.
                tables[section]["about"] = re.sub(r"\s*[\d,]+ rows\.$", "", line.strip())
    return {"tables": tables, "metrics": metrics}


@lru_cache(maxsize=None)
def _event_days(db: str) -> dict[str, int]:
    """The story day each later note becomes true, from the database itself."""
    conn = connect()
    try:
        rebate = conn.execute("SELECT MIN(created_at) FROM payouts "
                              "WHERE payout_type = 'rebate'").fetchone()[0]
        pause_end = conn.execute("SELECT MAX(ends_on) FROM fee_policies "
                                 "WHERE applies_to_group != 'all'").fetchone()[0]
    finally:
        conn.close()
    never = LAST_DAY + 1
    return {"rebates": day_of(rebate) if rebate else never,
            # An end date shows from the day after it (the fee_policies view).
            "half_pause_over": day_of(pause_end) + 1 if pause_end else never}


def _as_of(key, text: str, day: int) -> str:
    """`text`, or the earlier wording if it names something that hasn't happened
    on `day`. Any sentence that still names a later date is dropped."""
    if key in LATER_NOTES:
        event, before = LATER_NOTES[key]
        if day < _event_days(str(database_path()))[event]:
            text = before
    sentences = re.split(r"(?<=\.)\s+", text)
    kept = [t for t in sentences
            if not any(int(a or b) > day for a, b in _LATER_DATE.findall(t))]
    return " ".join(kept)


def _fmt(value) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


@lru_cache(maxsize=None)
def _values(day: int, path: str, db: str) -> dict[tuple[str, str], str]:
    """Allowed values as of `day`, worked out from the day views, for every
    column SCHEMA.md lists values for: dates as a range, up to 12 values as a
    list, and an id pattern ("U00001 style") as written. Nothing from later."""
    tables = _parse_schema(path)["tables"]
    out = {}
    with day_connection(day) as conn:
        for table in VIEWS:
            for col in view_columns(table):
                kind, _, _, allowed = tables.get(table, {}).get("columns", {}).get(
                    col, ("", "", "", ""))
                if not allowed or (table, col) in HIDDEN_COLUMNS:
                    continue
                if kind in ("date", "datetime"):
                    lo, hi = conn.execute(f"SELECT MIN({col}), MAX({col}) FROM {table}").fetchone()
                    out[(table, col)] = f"{lo[:10]} to {hi[:10]}" if lo else ""
                    continue
                n, nulls = conn.execute(f"SELECT COUNT(DISTINCT {col}), SUM({col} IS NULL) "
                                        f"FROM {table}").fetchone()
                if n <= MAX_LISTED:
                    listed = [_fmt(r[0]) for r in conn.execute(
                        f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL ORDER BY 1")]
                    out[(table, col)] = ", ".join(listed + (["nullable"] if nulls else []))
                else:
                    out[(table, col)] = allowed if _SAFE_VALUES.match(allowed) else ""
    return out


def day_schema(day: int) -> dict:
    """The tables, columns and metric definitions as they stand on story day
    `day`: {"tables": {table: {"about", "columns": {name: {"type", "key",
    "description", "values"}}}}, "metrics": [(name, definition)]}. Hidden
    columns are left out, recomputed ones described as of the day, value lists
    come from the day views, and no note names anything after the day."""
    check_day(day)
    path = str(_demo_dir() / "database" / "SCHEMA.md")
    parsed = _parse_schema(path)
    values = _values(day, path, str(database_path()))
    tables = {}
    for table in sorted(VIEWS):
        notes = parsed["tables"].get(table, {"about": "", "columns": {}})
        columns = {}
        for col in view_columns(table):
            if (table, col) in HIDDEN_COLUMNS:
                continue
            kind, key, about, _ = notes["columns"].get(col, ("", "", "", ""))
            about = AS_OF_DAY.get((table, col), about)
            columns[col] = {"type": kind, "key": key,
                            "description": _as_of((table, col), about, day),
                            "values": values.get((table, col), "")}
        tables[table] = {"about": _as_of((table, None), notes["about"], day), "columns": columns}
    metrics = [(name, _as_of(("metric", name), text, day)) for name, text in parsed["metrics"]]
    return {"tables": tables, "metrics": metrics}


@lru_cache(maxsize=None)
def _row_counts(day: int, db: str) -> dict[str, int]:
    with day_connection(day) as conn:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in VIEWS}


def tables(role: str, day: int) -> list[dict]:
    """The 8 tables as of `day`, without split columns unless `role` may see them."""
    schema = day_schema(day)["tables"]
    counts = _row_counts(day, str(database_path()))
    splits = can_see_splits(role)
    out = []
    for name in sorted(VIEWS):
        columns = []
        for col in view_columns(name):
            if (name, col) in HIDDEN_COLUMNS or ((name, col) in SPLIT_COLUMNS and not splits):
                continue
            note = schema[name]["columns"][col]
            columns.append({"name": col, "type": note["type"], "description": note["description"],
                            "split": (name, col) in SPLIT_COLUMNS})
        out.append({"name": name, "about": schema[name]["about"],
                    "rows": counts[name], "columns": columns})
    return out


def catalog(role: str, day: int) -> dict:
    return {
        "day": day,
        "can_see_splits": can_see_splits(role),
        "tables": tables(role, day),
        "queries": [{"id": q.id, "title": q.title, "sql": q.sql, "split": q.split,
                     "chart_hint": q.chart_hint} for q in visible_queries(role, day)],
    }


def default_queries(role: str, day: int | None = None) -> list[str]:
    """The role's default widgets; on `day`, only those available then."""
    return [i for i in DEFAULT_QUERIES.get(role, ()) if query_by_id(i)
            and (can_see_splits(role) or not query_by_id(i).split)
            and (day is None or query_by_id(i).available(day))]

