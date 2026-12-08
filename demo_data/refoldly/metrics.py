"""Named numbers used in the text. resolve(key) gives the SQL, the display format and the moment
from which the number is knowable. build_content.py renders from it, validate.py checks against it.

Keys end in a day number. Examples: cc13 (checkout completion, Nov 13), ppdrop13 (payout per order
versus baseline), cc42_13 (completion on app 4.2), ccsofar13_17 (Nov 13 up to 5 pm), cc_base.
"""
import datetime as dt
import re

BASE = "BETWEEN '2026-11-03' AND '2026-11-09'"


def ds(d):
    return f"2026-11-{int(d):02d}"


def span(a, b):
    return f"BETWEEN '{ds(a)}' AND '{ds(b)}'"


SALE = "orders o JOIN payouts p ON p.order_id = o.order_id AND p.payout_type = 'sale'"
CS_U = "checkout_sessions c JOIN users u ON u.user_id = c.buyer_id"
CC = "100.0*SUM(completed)/COUNT(*)"

# daily value expression by metric: (sql for one day, kind)
DAILY = {
    "cc": (f"SELECT {CC} FROM checkout_sessions WHERE session_date = '{{d}}'", "pct"),
    "pp": (f"SELECT AVG(p.net_amount) FROM {SALE} WHERE o.order_date = '{{d}}'", "usd"),
    "ip": ("SELECT AVG(item_price) FROM orders WHERE order_date = '{d}'", "usd"),
    "bt": ("SELECT AVG(buyer_total) FROM orders WHERE order_date = '{d}'", "usd"),
    "fr": ("SELECT SUM(buyer_fee + seller_fee) FROM orders WHERE order_date = '{d}'", "usd0"),
    "fpo": ("SELECT AVG(buyer_fee + seller_fee) FROM orders WHERE order_date = '{d}'", "usd"),
    "starts": ("SELECT COUNT(*) FROM checkout_sessions WHERE session_date = '{d}'", "int"),
    "orders": ("SELECT COUNT(*) FROM orders WHERE order_date = '{d}'", "int"),
    "visits": ("SELECT SUM(event_count) FROM app_events WHERE event_type='visit' AND event_date = '{d}'", "int"),
    "err": ("SELECT SUM(event_count) FROM app_events WHERE event_type='app_error' AND event_date = '{d}'", "int"),
    "imgerr": ("SELECT SUM(event_count) FROM app_events WHERE error_code='image_upload_failed' AND event_date = '{d}'", "int"),
    "rating": ("SELECT AVG(rating_value) FROM app_events WHERE event_type='rating' AND event_date = '{d}'", "dec2"),
    "tix": ("SELECT COUNT(*) FROM support_tickets WHERE opened_date = '{d}'", "int"),
    "feetix": ("SELECT COUNT(*) FROM support_tickets WHERE topic='fees_and_charges' AND opened_date = '{d}'", "int"),
    "paytix": ("SELECT COUNT(*) FROM support_tickets WHERE topic='payout_amount' AND opened_date = '{d}'", "int"),
    "bugtix": ("SELECT COUNT(*) FROM support_tickets WHERE topic='app_bug' AND opened_date = '{d}'", "int"),
    "refund": ("SELECT SUM(refund_amount) FROM orders WHERE date(refunded_at) = '{d}'", "usd0"),
    "delist": ("SELECT COUNT(*) FROM listings WHERE date(delisted_at) = '{d}'", "int"),
    "speed": ("SELECT 1.0*SUM(avg_load_ms*event_count)/SUM(event_count) FROM app_events WHERE event_type='visit' AND event_date = '{d}'", "int"),
    "signups": ("SELECT COUNT(*) FROM users WHERE signup_date = '{d}'", "int"),
    "over60": ("SELECT 100.0*SUM(item_price >= 60)/COUNT(*) FROM orders WHERE order_date = '{d}'", "pct"),
    "share42": ("SELECT 100.0*SUM(app_version='4.2')/COUNT(*) FROM checkout_sessions WHERE session_date = '{d}'", "pct"),
}
FIXED = {
    # group comparison over spans: use ccA_14_16 style, handled below
    "rebate_n": ("SELECT COUNT(*) FROM payouts WHERE payout_type='rebate'", "int", 20.66),
    "rebate_total": ("SELECT SUM(net_amount) FROM payouts WHERE payout_type='rebate'", "usd0", 20.66),
    "split_rev": ("SELECT SUM(buyer_fee+seller_fee) FROM orders JOIN fee_policies USING(policy_id) WHERE policy_name='Split Fees'", "usd0", 20),
    "split_orders": ("SELECT COUNT(*) FROM orders JOIN fee_policies USING(policy_id) WHERE policy_name='Split Fees'", "int", 20),
    "split_buyerfee": ("SELECT SUM(buyer_fee) FROM orders JOIN fee_policies USING(policy_id) WHERE policy_name='Split Fees'", "usd0", 20),
    "n_buyers": ("SELECT COUNT(*) FROM users WHERE is_buyer=1 AND signup_date < '2026-11-01'", "int", 1),
    "n_sellers": ("SELECT COUNT(*) FROM users WHERE is_seller=1 AND signup_date < '2026-11-01'", "int", 1),
    "n_top": ("SELECT COUNT(*) FROM users WHERE seller_tier='top' AND signup_date < '2026-11-01'", "int", 1),
    "live_at_launch": ("SELECT COUNT(*) FROM listings WHERE listed_at<'2026-11-10' AND (sold_at IS NULL OR sold_at>='2026-11-10') AND (delisted_at IS NULL OR delisted_at>='2026-11-10')", "int", 10),
    "payaband42_13": ("SELECT COUNT(*) FROM checkout_sessions WHERE session_date='2026-11-13' AND app_version='4.2' AND abandoned_step='payment'", "int", 14),
    "lost42_13": ("SELECT COUNT(*) FROM checkout_sessions WHERE session_date='2026-11-13' AND app_version='4.2' AND completed=0", "int", 14),
    "payaband_pct42_13": ("SELECT 100.0*SUM(abandoned_step='payment')/COUNT(*) FROM checkout_sessions WHERE session_date='2026-11-13' AND app_version='4.2' AND completed=0", "pct", 14),
    "payaband_pct_base": (f"SELECT 100.0*SUM(abandoned_step='payment')/COUNT(*) FROM checkout_sessions WHERE session_date {BASE} AND completed=0", "pct", 10),
    "feetix_open_16": ("SELECT COUNT(*) FROM support_tickets WHERE topic='fees_and_charges' AND opened_at < '2026-11-17' AND (solved_at IS NULL OR solved_at >= '2026-11-17')", "int", 17),
    "feecomplaint_refunds": ("SELECT COUNT(*) FROM orders WHERE refund_reason='fee_complaint' AND refunded_at BETWEEN '2026-11-10' AND '2026-11-19 23:59:59'", "int", 20),
}


def resolve(key):
    """-> (sql, kind, asof) where asof is a datetime from which the value is complete."""
    def asof(day_float):
        return dt.datetime(2026, 11, 1) + dt.timedelta(days=day_float - 1)

    if key in FIXED:
        sql, kind, d = FIXED[key]
        return sql, kind, asof(d)
    m = re.fullmatch(r"(\w+?)_base", key)
    if m and m[1] in DAILY:
        sql, kind = DAILY[m[1]]
        inner = " UNION ALL ".join(f"SELECT ({sql.format(d=ds(d))}) AS v" for d in range(3, 10))
        return f"SELECT AVG(v) FROM ({inner})", kind, asof(10)
    m = re.fullmatch(r"(cc|pp)drop(\d+)", key)
    if m:
        b, _, _ = resolve(m[1] + "_base")
        s, _, a = resolve(m[1] + m[2])
        return f"SELECT 100.0*(1 - ({s})/({b}))", "pct", max(a, asof(10))
    m = re.fullmatch(r"cc(4[012])_(\d+)", key)
    if m:
        v = f"{m[1][0]}.{m[1][1]}"
        return f"SELECT {CC} FROM checkout_sessions WHERE session_date='{ds(m[2])}' AND app_version='{v}'", "pct", asof(int(m[2]) + 1)
    m = re.fullmatch(r"cc(4[012])_(\d+)_(\d+)", key)
    if m:
        v = f"{m[1][0]}.{m[1][1]}"
        return f"SELECT {CC} FROM checkout_sessions WHERE session_date {span(m[2], m[3])} AND app_version='{v}'", "pct", asof(int(m[3]) + 1)
    m = re.fullmatch(r"cc([AB])_(\d+)_(\d+)", key)
    if m:
        return f"SELECT {CC} FROM {CS_U} WHERE session_date {span(m[2], m[3])} AND fee_group='{m[1]}'", "pct", asof(int(m[3]) + 1)
    m = re.fullmatch(r"pp([AB])_(\d+)_(\d+)", key)
    if m:
        return f"SELECT AVG(p.net_amount) FROM {SALE} JOIN users u ON u.user_id=o.buyer_id WHERE order_date {span(m[2], m[3])} AND fee_group='{m[1]}'", "usd", asof(int(m[3]) + 1)
    m = re.fullmatch(r"(cc|pp|ccsofar|ppsofar)sofar(\d+)_(\d+)", key) or re.fullmatch(r"(cc|pp|starts|feetix)sofar(\d+)_(\d+)", key)
    if m:
        cut = f"{ds(m[2])} {int(m[3]):02d}:00:00"
        a = asof(int(m[2])) + dt.timedelta(hours=int(m[3]))
        if m[1] == "cc":
            return f"SELECT {CC} FROM checkout_sessions WHERE session_date='{ds(m[2])}' AND started_at < '{cut}'", "pct", a
        if m[1] == "pp":
            return f"SELECT AVG(p.net_amount) FROM {SALE} WHERE o.order_date='{ds(m[2])}' AND o.ordered_at < '{cut}'", "usd", a
        if m[1] == "feetix":
            return f"SELECT COUNT(*) FROM support_tickets WHERE topic='fees_and_charges' AND opened_date='{ds(m[2])}' AND opened_at < '{cut}'", "int", a
        return f"SELECT COUNT(*) FROM checkout_sessions WHERE session_date='{ds(m[2])}' AND started_at < '{cut}'", "int", a
    m = re.fullmatch(r"repriced(_pct)?_(\d+)", key)
    if m:
        flt = FIXED["live_at_launch"][0].split("WHERE")[1]
        e = "SUM(repriced_at BETWEEN '2026-11-10' AND '%s 23:59:59')" % ds(m[2])
        e = f"100.0*{e}/COUNT(*)" if m[1] else e
        return f"SELECT {e} FROM listings WHERE {flt}", "pct" if m[1] else "int", asof(int(m[2]) + 1)
    m = re.fullmatch(r"(tix|feetix|paytix|orders|fr|refund|delist|starts|visits|signups)_(\d+)_(\d+)", key)
    if m:
        sql, kind = DAILY[m[1]]
        inner = " UNION ALL ".join(f"SELECT ({sql.format(d=ds(d))}) AS v" for d in range(int(m[2]), int(m[3]) + 1))
        return f"SELECT SUM(v) FROM ({inner})", kind, asof(int(m[3]) + 1)
    m = re.fullmatch(r"([a-z]+?(?:42)?)(\d+)", key)
    if key.startswith("over60_"):
        m = re.fullmatch(r"(over60)_(\d+)", key)
    if key.startswith("share42_"):
        m = re.fullmatch(r"(share42)_(\d+)", key)
    if m and m[1] in DAILY:
        sql, kind = DAILY[m[1]]
        return sql.format(d=ds(m[2])), kind, asof(int(m[2]) + 1)
    raise KeyError(key)


def fmt(value, kind, opt=None):
    nd = int(opt) if opt not in (None, "") else None
    if kind == "pct":
        return f"{value:.{1 if nd is None else nd}f}%"
    if kind == "usd":
        return f"${value:,.{2 if nd is None else nd}f}"
    if kind == "usd0":
        return f"${value:,.{0 if nd is None else nd}f}"
    if kind == "dec2":
        return f"{value:.{2 if nd is None else nd}f}"
    return f"{round(value):,}"
