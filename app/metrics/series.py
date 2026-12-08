"""Daily numbers from the Refoldly database (read-only SQLite, Synthetic).

Every query is a GROUP BY over the whole month, read once and cached: the file
never changes while the app runs. Callers only ever get days 1 to `upto_day`,
so nothing after the story day leaves this module.

Definitions follow demo_data/refoldly/database/SCHEMA.md and the data
generator's demo_data/refoldly/metrics.py. Baseline is the mean of the daily
values for days 3 to 9, before launch.

Whole-company series live in DAILY. Splits (by app version, checkout step,
platform, fee group) live in split() and are only for dashboards, never for
chat.
"""

import datetime as dt
import os
import sqlite3
from functools import lru_cache
from pathlib import Path

FIRST_DAY, LAST_DAY = 1, 30
BASELINE_DAYS = (3, 9)
REPO_ROOT = Path(__file__).resolve().parents[2]


def database_path() -> Path:
    """COX_METRICS_DB, else the shipped prebuilt/refoldly.sqlite."""
    value = os.getenv("COX_METRICS_DB", "").strip()
    return Path(value) if value else REPO_ROOT / "prebuilt" / "refoldly.sqlite"


def connect() -> sqlite3.Connection:
    """A read-only connection. Writes raise sqlite3.OperationalError."""
    uri = f"{database_path().resolve().as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def iso(day: int) -> str:
    return (dt.date(2026, 11, 1) + dt.timedelta(days=day - 1)).isoformat()


def day_of(iso_date: str) -> int:
    return (dt.date.fromisoformat(iso_date[:10]) - dt.date(2026, 11, 1)).days + 1


def check_day(day: int) -> int:
    if not isinstance(day, int) or not FIRST_DAY <= day <= LAST_DAY:
        raise ValueError(f"Story day must be {FIRST_DAY} to {LAST_DAY}, got {day!r}")
    return day


SALE = "orders o JOIN payouts p ON p.order_id = o.order_id AND p.payout_type = 'sale'"

# name -> (SQL returning (date, value) rows, value on a day with no rows)
# Sums and counts are 0 on an empty day; averages and rates have no default.
DAILY: dict[str, tuple[str, float | None]] = {
    # checkout_sessions: SUM(completed) / COUNT(*) by session_date, in percent
    "completion": ("SELECT session_date, 100.0 * SUM(completed) / COUNT(*) "
                   "FROM checkout_sessions GROUP BY 1", None),
    "starts": ("SELECT session_date, COUNT(*) FROM checkout_sessions GROUP BY 1", 0),
    "completions": ("SELECT session_date, SUM(completed) FROM checkout_sessions GROUP BY 1", 0),
    "payment_quit": ("SELECT session_date, 100.0 * SUM(abandoned_step = 'payment') / COUNT(*) "
                     "FROM checkout_sessions GROUP BY 1", None),
    "split_fees_share": ("SELECT c.session_date, "
                         "100.0 * SUM(f.policy_name = 'Split Fees') / COUNT(*) "
                         "FROM checkout_sessions c JOIN fee_policies f USING (policy_id) "
                         "GROUP BY 1", None),
    "share_42": ("SELECT session_date, 100.0 * SUM(app_version = '4.2') / COUNT(*) "
                 "FROM checkout_sessions GROUP BY 1", None),
    "orders": ("SELECT order_date, COUNT(*) FROM orders GROUP BY 1", 0),
    "item_price": ("SELECT order_date, AVG(item_price) FROM orders GROUP BY 1", None),
    "fee_revenue": ("SELECT order_date, SUM(buyer_fee + seller_fee) FROM orders GROUP BY 1", 0),
    "fee_per_order": ("SELECT order_date, AVG(buyer_fee + seller_fee) FROM orders GROUP BY 1",
                      None),
    "refunds": ("SELECT date(refunded_at), SUM(refund_amount) FROM orders "
                "WHERE refunded_at IS NOT NULL GROUP BY 1", 0),
    "payout_per_order": (f"SELECT o.order_date, AVG(p.net_amount) FROM {SALE} GROUP BY 1", None),
    "missing_payouts": ("SELECT o.order_date, SUM(NOT EXISTS (SELECT 1 FROM payouts p "
                        "WHERE p.order_id = o.order_id AND p.payout_type = 'sale')) "
                        "FROM orders o GROUP BY 1", 0),
    "rebates": ("SELECT date(created_at), SUM(net_amount) FROM payouts "
                "WHERE payout_type = 'rebate' GROUP BY 1", 0),
    "visits": ("SELECT event_date, SUM(event_count) FROM app_events "
               "WHERE event_type = 'visit' GROUP BY 1", 0),
    "errors_per_1k": ("SELECT event_date, 1000.0 * SUM(CASE WHEN event_type = 'app_error' "
                      "THEN event_count END) / SUM(CASE WHEN event_type = 'visit' "
                      "THEN event_count END) FROM app_events GROUP BY 1", None),
    "speed": ("SELECT event_date, 1.0 * SUM(avg_load_ms * event_count) / SUM(event_count) "
              "FROM app_events WHERE event_type = 'visit' GROUP BY 1", None),
    "rating": ("SELECT event_date, AVG(rating_value) FROM app_events "
               "WHERE event_type = 'rating' GROUP BY 1", None),
    "tickets": ("SELECT opened_date, COUNT(*) FROM support_tickets GROUP BY 1", 0),
    "payout_tickets": ("SELECT opened_date, COUNT(*) FROM support_tickets "
                       "WHERE topic = 'payout_amount' GROUP BY 1", 0),
    "signups": ("SELECT signup_date, COUNT(*) FROM users GROUP BY 1", 0),
    "paid_signups": ("SELECT signup_date, COUNT(*) FROM users "
                     "WHERE acquisition_channel = 'paid_social' GROUP BY 1", 0),
    "delisted": ("SELECT date(delisted_at), COUNT(*) FROM listings "
                 "WHERE delisted_at IS NOT NULL GROUP BY 1", 0),
}


@lru_cache(maxsize=None)
def _month(name: str) -> tuple:
    """All 30 days of one series, day 1 first."""
    sql, empty = DAILY[name]
    conn = connect()
    try:
        rows = dict(conn.execute(sql).fetchall())
    finally:
        conn.close()
    return tuple(rows.get(iso(d), empty) for d in range(FIRST_DAY, LAST_DAY + 1))


def series(name: str, upto_day: int) -> list[float]:
    """Daily values for days 1 to `upto_day`. KeyError for an unknown name."""
    if name not in DAILY:
        raise KeyError(name)
    return list(_month(name)[:check_day(upto_day)])


def value(name: str, day: int) -> float | None:
    return series(name, day)[-1]


def baseline(name: str) -> float:
    """Mean of the daily values for days 3 to 9 (frozen before launch)."""
    first, last = BASELINE_DAYS
    return _mean(series(name, last)[first - 1:])


def baseline_asof(name: str, day: int) -> float | None:
    """The baseline as known on `day`: days 3 to min(day, 9). None before day 3."""
    first, last = BASELINE_DAYS
    known = series(name, min(check_day(day), last))[first - 1:]
    return _mean(known) if known else None


def _mean(values) -> float:
    present = [v for v in values if v is not None]
    return sum(present) / len(present)


# --- splits: dashboards only, never chat ---------------------------------

SPLITS = {
    "app_version": ("SELECT app_version, 100.0 * SUM(completed) / COUNT(*), COUNT(*) "
                    "FROM checkout_sessions WHERE session_date = ? GROUP BY 1 ORDER BY 1"),
    "platform": ("SELECT platform, 100.0 * SUM(completed) / COUNT(*), COUNT(*) "
                 "FROM checkout_sessions WHERE session_date = ? GROUP BY 1 ORDER BY 1"),
    "fee_group": ("SELECT u.fee_group, 100.0 * SUM(c.completed) / COUNT(*), COUNT(*) "
                  "FROM checkout_sessions c JOIN users u ON u.user_id = c.buyer_id "
                  "WHERE c.session_date = ? AND u.fee_group IS NOT NULL GROUP BY 1 ORDER BY 1"),
    "quit_step": ("SELECT abandoned_step, 100.0 * COUNT(*) / "
                  "(SELECT COUNT(*) FROM checkout_sessions WHERE session_date = ?1), COUNT(*) "
                  "FROM checkout_sessions WHERE session_date = ?1 AND completed = 0 "
                  "GROUP BY 1 ORDER BY 1"),
}


@lru_cache(maxsize=None)
def _split(name: str, day: int) -> tuple:
    conn = connect()
    try:
        return tuple(conn.execute(SPLITS[name], (iso(day),)).fetchall())
    finally:
        conn.close()


def split(name: str, day: int) -> dict[str, dict]:
    """One day's completion (or quit share) by a split: {key: {"pct", "n"}}."""
    return {key: {"pct": pct, "n": n} for key, pct, n in _split(name, check_day(day))}


# --- fixed facts read from the database ----------------------------------

@lru_cache(maxsize=None)
def fee_policies() -> tuple[dict, ...]:
    conn = connect()
    conn.row_factory = sqlite3.Row
    try:
        return tuple(dict(r) for r in conn.execute("SELECT * FROM fee_policies ORDER BY policy_id"))
    finally:
        conn.close()


def launch_day() -> int:
    """First day Split Fees was in force."""
    return min(day_of(p["starts_on"]) for p in fee_policies() if p["policy_name"] == "Split Fees")


def rollback_day() -> int | None:
    """First day of an all-buyers Classic row that started after Split Fees."""
    launch = launch_day()
    days = [day_of(p["starts_on"]) for p in fee_policies()
            if p["policy_name"] == "Classic" and p["applies_to_group"] == "all"
            and day_of(p["starts_on"]) > launch]
    return min(days) if days else None


@lru_cache(maxsize=None)
def _repriced(day: int) -> tuple[int, int]:
    """Of listings live at launch, how many lowered their price from launch to `day`."""
    launch = iso(launch_day())
    sql = ("SELECT SUM(repriced_at BETWEEN ?1 AND ?2 || ' 23:59:59'), COUNT(*) FROM listings "
           "WHERE listed_at < ?1 AND (sold_at IS NULL OR sold_at >= ?1) "
           "AND (delisted_at IS NULL OR delisted_at >= ?1)")
    conn = connect()
    try:
        repriced, live = conn.execute(sql, (launch, iso(day))).fetchone()
    finally:
        conn.close()
    return int(repriced or 0), int(live)


def repriced(day: int) -> tuple[int, int]:
    """(repriced, live at launch) up to `day`. Only meaningful from launch day on."""
    return _repriced(check_day(day))
