"""Headline numbers for chat: whole-company daily totals only.

Chat must never see a split by app version, checkout step, platform, fee group
or segment, so the cause stays hidden until people share their documents.
pick_headline reads only HEADLINE names from series.DAILY; the splits in
series.split() are unreachable from here.

Numbers use the dashboard's scale: completion in percent to one place (48.1),
money in dollars to the cent, counts as whole numbers. `unit` says which.
"""

import re

from app.metrics.series import BASELINE_DAYS, baseline_asof, check_day, series

HEADLINE: dict[str, str] = {
    "completion": "checkout completion",
    "payout_per_order": "payout per order",
    "orders": "orders",
    "item_price": "item price",
    "fee_revenue": "fee revenue",
    "refunds": "refunds",
    "rating": "rating",
    "tickets": "tickets",
    "signups": "sign-ups",
    "visits": "visits",
}

# name -> how values are given to chat
UNIT = {"completion": "percent", "payout_per_order": "usd", "orders": "count",
        "item_price": "usd", "fee_revenue": "usd", "refunds": "usd", "rating": "stars",
        "tickets": "count", "signups": "count", "visits": "count"}

# A fixed keyword map. Order of first appearance in the question decides rank.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "completion": (r"\bcheckouts?\b", r"\bcomplet", r"\bconver", r"\bquit", r"\babandon",
                   r"\bdrop.?off"),
    "payout_per_order": (r"\bearn", r"\bpayouts?\b", r"\btake.?home", r"\bpaid out",
                         r"\bseller pay\b"),
    "orders": (r"\borders?\b", r"\bsales\b", r"\bsold\b"),
    "item_price": (r"\bitem prices?\b", r"\bprices?\b", r"\breprice", r"\bpricing\b"),
    "fee_revenue": (r"\brevenue", r"\bfees?\b", r"\btake rate"),
    "refunds": (r"\brefund",),
    "rating": (r"\bratings?\b", r"\bstars?\b", r"\breviews?\b"),
    "tickets": (r"\btickets?\b", r"\bsupport\b", r"\bcomplain"),
    "signups": (r"\bsign.?ups?\b", r"\bsigned up\b", r"\bnew users?\b"),
    "visits": (r"\bvisits?\b", r"\bvisitors?\b", r"\btraffic\b"),
}
MAX_PICKS = 3


def _first_match(name: str, question: str) -> int | None:
    hits = [m.start() for p in KEYWORDS[name] if (m := re.search(p, question))]
    return min(hits) if hits else None


def _shape(name: str, v: float | None) -> float | int | None:
    if v is None:
        return None
    unit = UNIT[name]
    if unit == "percent":
        return round(v, 1)
    if unit == "count":
        return int(round(v))
    return round(v, 2)


def pick_headline(question: str, day: int) -> list[dict]:
    """Up to 3 headline series a question is about, read up to the story day.

    Each is {name, label, unit, values, baseline, cite}; values run from day 3
    (the baseline's first day) to `day`.
    """
    check_day(day)
    text = question.lower()
    ranked = sorted((pos, name) for name in HEADLINE
                    if (pos := _first_match(name, text)) is not None)
    start = min(BASELINE_DAYS[0], day)
    days = f"day {day}" if start == day else f"days {start} to {day}"
    picks = []
    for _, name in ranked[:MAX_PICKS]:
        label = HEADLINE[name]
        picks.append({
            "name": name,
            "label": label,
            "unit": UNIT[name],
            "values": [_shape(name, v) for v in series(name, day)[start - 1:]],
            "baseline": _shape(name, baseline_asof(name, day)),
            "cite": f"Data: {label}, {days}",
        })
    return picks
