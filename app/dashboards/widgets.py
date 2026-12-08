"""Role dashboards. Code computes every number; no model call.

Each role keeps the same widgets all month. Rules only change the order:
- normal: the role's normal widgets, then its alert widgets
- break (alert on): alert widgets move above normal ones
- rollback (alert on and an all-buyers Classic row started after Split
  Fees): one widget per role moves to the very top
- Fees 2.0: once the draft exists and the viewer can read it, a link to it
  sits above everything

Numbers are open to everyone. A widget that quotes a document follows the
personal-room rule: the quote, and any words only that document supplies,
show only if its collection is in the viewer's personal-room scope and the
document exists by the story day.

Values and sources follow docs/refoldly-situation.md section 5.
"""

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from app.access.scope import personal_room, visible_scope
from app.metrics import breaks
from app.metrics.series import (
    REPO_ROOT, baseline_asof, check_day, launch_day, repriced, rollback_day, series, split,
)

NOTHING_YET = "Nothing internal on this yet"
SPARK_DAYS = 7


# --- documents the widgets quote -----------------------------------------

def _demo_dir() -> Path:
    return Path(os.getenv("COX_DEMO_DATA", str(REPO_ROOT / "demo_data" / "refoldly")))


@lru_cache(maxsize=None)
def _manifest_items() -> dict[str, dict]:
    manifest = json.loads((_demo_dir() / "manifest.json").read_text())
    return {item["id"]: item for item in manifest["items"]}


@lru_cache(maxsize=None)
def _press() -> tuple[dict, ...]:
    data = json.loads((_demo_dir() / "news_simulated.json").read_text())
    return tuple(sorted(data["items"], key=lambda i: i["day"]))


# key -> (manifest item id, verbatim line from that document)
QUOTES = {
    "board_note": ("rf-doc-07", "I promised the date in the room. Nobody here had costed it."),
    "prd": ("rf-doc-01", "Pass-through: sellers lower list prices when their fee drops, "
                         "because they can net the same on a cheaper listing."),
    "dev_doc": ("rf-doc-04", "Deferred to 4.3. The store cut was noon today and launch is "
                             "Tuesday Nov 10."),
    "campaign": ("rf-doc-02", "Keep More of every sale."),
    "fee_model": ("rf-doc-05", "The model holds conversion flat and holds the item price flat, "
                               "in all twelve months."),
}
FEES2_DRAFT = "rf-doc-12"

# Dates the documents give, not the database.
CAMPAIGN_LIVE_DAY = 10     # GTM plan calendar: "Tue Nov 10, 9 am ... paid social starts"
CAMPAIGN_OFF_DAY = 15      # "Keep More is off", Nov 15: "Paused all of it at 6 tonight"
STORE_REVIEW_DAY = 25      # #release-train, Nov 25: "4.3 in review with the stores. 2231 is in it."

# Who owns it: a fixed map of area to owner, not taken from documents.
OWNERS = (("app", "ishan", "tech-release-gap"), ("PRD", "theo", "prod-prd"),
          ("model", "peter", "fin-fee-model"), ("ad", "dalia", "mkt-campaign"))


def _planned_reprice_pct() -> str:
    """The PRD's assumed share of sellers who'd reprice, as the PRD states it."""
    for a in _manifest_items()[QUOTES["prd"][0]]["assumptions"]:
        if "share of sellers expected to reprice" in a["reason"]:
            return a["text"]
    raise LookupError("PRD repricing assumption missing from the manifest")


@dataclass(frozen=True)
class Ctx:
    day: int
    visible: frozenset[str]

    def can_read(self, item_id: str) -> bool:
        item = _manifest_items()[item_id]
        return item["collection"] in self.visible and item["day"] <= self.day

    def quote(self, key: str) -> dict | None:
        item_id, text = QUOTES[key]
        if not self.can_read(item_id):
            return None
        item = _manifest_items()[item_id]
        return {"doc_id": item_id, "title": item["title"], "collection": item["collection"],
                "text": text}


# --- formatting ----------------------------------------------------------

def _change(v: float | None, b: float | None) -> float | None:
    if v is None or not b:
        return None
    pct = round(100.0 * (v / b - 1), 1)
    return 0.0 if pct == 0 else pct


def _signed(pct: float) -> str:
    return f"{pct:+.1f}%" if pct else "0.0%"


def _round(v, digits):
    if v is None:
        return None
    return int(round(v)) if digits == 0 else round(v, digits)


def _spark(name: str, day: int, digits: int) -> list:
    return [_round(v, digits) for v in series(name, day)[-SPARK_DAYS:]]


def _result(value=None, text="", baseline=None, change=None, spark=None, detail=None,
            quote=None, link=None) -> dict:
    return {"value": value, "baseline": None if baseline is None else round(baseline, 4),
            "change": change, "spark": spark, "text": text, "detail": detail,
            "quote": quote, "link": link}


def trend(name: str, fmt: Callable[[float], str], digits: int,
          base_fmt: Callable[[float], str] | None = None) -> Callable[[Ctx], dict]:
    """A daily series: '479 (-4.0%)', or with base_fmt '6 tickets (base 6.3)'."""
    def compute(ctx: Ctx) -> dict:
        v = series(name, ctx.day)[-1]
        b = baseline_asof(name, ctx.day)
        change = _change(v, b)
        if b is None:
            text = fmt(v)
        elif base_fmt:
            text = f"{fmt(v)} (base {base_fmt(b)})"
        else:
            text = f"{fmt(v)} ({_signed(change)})"
        return _result(v, text, b, change, _spark(name, ctx.day, digits))
    return compute


# --- widgets that need more than one series ------------------------------

def company_news(ctx: Ctx) -> dict:
    items = [i for i in _press() if i["day"] <= ctx.day]
    if not items:
        return _result(0, "none yet", detail={"items": []})
    text = f"{len(items)} item{'s' if len(items) != 1 else ''}"
    newest = items[-1]
    if newest["day"] == ctx.day:
        short = newest["headline"].removeprefix("Refoldly ").split(",")[0]
        text += f", newest: {short}"
    detail = {"items": [{k: i[k] for k in ("id", "day", "headline", "tag")} for i in items]}
    return _result(len(items), text, detail=detail)


def revenue_at_risk(ctx: Ctx) -> dict:
    """(baseline rate x starts - completions) x baseline fee per order, never below zero."""
    rate, fee = baseline_asof("completion", ctx.day), baseline_asof("fee_per_order", ctx.day)
    if rate is None or fee is None:
        return _result(None, "no baseline yet")
    starts, done = series("starts", ctx.day)[-1], series("completions", ctx.day)[-1]
    lost = max(0.0, rate / 100.0 * starts - done)
    amount = lost * fee
    return _result(round(amount, 2), f"${amount:,.0f}, {round(lost)} orders",
                   detail={"orders": round(lost), "fee_per_order": round(fee, 2),
                           "baseline_rate": round(rate, 2), "starts": starts,
                           "completions": done})


def who_owns_it(ctx: Ctx) -> dict:
    owners = [{"area": area, "member": member, "linked": collection in ctx.visible}
              for area, member, collection in OWNERS]
    rollback = rollback_day()
    if breaks.alert_on(ctx.day):
        value, text = len(owners), f"{len(owners)} people"
        if rollback is not None and rollback <= ctx.day:
            text += ", rollback done"
    elif breaks.has_fired(ctx.day):
        value, text = None, "closed"
    else:
        value, text = None, "nobody yet"
    return _result(value, text, detail={"owners": owners}, quote=ctx.quote("board_note"))


def adoption(ctx: Ctx) -> dict:
    v = series("split_fees_share", ctx.day)[-1]
    return _result(v, f"{v:.0f}%", spark=_spark("split_fees_share", ctx.day, 1))


def checkout_funnel(ctx: Ctx) -> dict:
    result = trend("payment_quit", lambda v: f"{v:.1f}%", 1, lambda b: f"{b:.1f}%")(ctx)
    result["detail"] = {"steps": split("quit_step", ctx.day)}
    return result


def prd_assumption(ctx: Ctx) -> dict:
    quote = ctx.quote("prd")
    if ctx.day < launch_day():
        return _result(None, "not launched", quote=quote)
    done, live = repriced(ctx.day)
    pct = 100.0 * done / live
    detail = {"repriced": done, "live_at_launch": live}
    text = f"{pct:.1f}%"
    if quote:
        planned = _planned_reprice_pct()
        text += f" vs {planned} planned"
        detail["planned"] = planned
    return _result(pct, text, detail=detail, quote=quote)


def releases(ctx: Ctx) -> dict:
    shares = series("share_42", ctx.day)
    v = shares[-1]
    live_since = next((d for d, s in enumerate(shares, start=1) if s), None)
    rollback = rollback_day()
    if rollback is not None and rollback > ctx.day:
        rollback = None
    detail = {"live_since": live_since, "fee_rollback_day": rollback}
    return _result(v, f"4.2 at {v:.1f}%", spark=_spark("share_42", ctx.day, 1), detail=detail)


def late_fee_screen(ctx: Ctx) -> dict:
    by_version = split("app_version", ctx.day)
    v41 = by_version.get("4.1", {}).get("pct")
    if "4.2" not in by_version:
        text = f"4.1 {v41:.1f}%, no 4.2 yet"
        value = None
    else:
        value = by_version["4.2"]["pct"]
        text = f"4.2 {value:.1f}%, 4.1 {v41:.1f}%"
    return _result(value, text, detail={"by_version": by_version})


def deferred_fix(ctx: Ctx) -> dict:
    quote = ctx.quote("dev_doc")
    if quote is None:
        return _result(None, NOTHING_YET)
    text = "4.3 in store review" if ctx.day >= STORE_REVIEW_DAY else "in 4.3"
    return _result(None, text, quote=quote)


def campaign_to_pause(ctx: Ctx) -> dict:
    quote = ctx.quote("campaign")
    if quote is None:
        return _result(None, NOTHING_YET)
    if ctx.day < CAMPAIGN_LIVE_DAY:
        text = "Keep More, planned"
    elif ctx.day < CAMPAIGN_OFF_DAY:
        text = "Keep More, live"
    elif breaks.alert_on(ctx.day):
        text = f"off since day {CAMPAIGN_OFF_DAY}"
    else:
        text = "off"
    return _result(None, text, quote=quote)


def data_checks(ctx: Ctx) -> dict:
    done = series("completions", ctx.day)[-1]
    orders = series("orders", ctx.day)[-1]
    missing = series("missing_payouts", ctx.day)[-1]
    sign = "=" if done == orders else "vs"
    return _result(missing, f"{done:,} {sign} {orders:,}, {missing} missing payouts",
                   detail={"completions": done, "orders": orders, "missing_payouts": missing})


def segment_that_dropped(ctx: Ctx) -> dict:
    groups = split("fee_group", ctx.day)
    text = ", ".join(f"group {g} {s['pct']:.1f}%" for g, s in groups.items())
    detail = {"fee_group": groups, "app_version": split("app_version", ctx.day),
              "platform": split("platform", ctx.day)}
    return _result(None, text, detail=detail)


def rebate_cost(ctx: Ctx) -> dict:
    total = sum(series("rebates", ctx.day))
    return _result(total, f"${total:,.0f}")


def flat_conversion(ctx: Ctx) -> dict:
    """Completion against the fee model, which held conversion flat (0% change)."""
    v = series("completion", ctx.day)[-1]
    b = baseline_asof("completion", ctx.day)
    change = _change(v, b)
    quote = ctx.quote("fee_model")
    if change is None:
        return _result(None, "no baseline yet", quote=quote)
    text = _signed(change) + (" vs no change" if quote else "")
    return _result(change, text, b, change, _spark("completion", ctx.day, 1), quote=quote)


# --- the one table of widgets --------------------------------------------

@dataclass(frozen=True)
class Widget:
    id: str
    title: str
    source: str
    compute: Callable[[Ctx], dict]


def _usd0(v): return f"${v:,.0f}"
def _int(v): return f"{v:,.0f}"
def _pct1(v): return f"{v:.1f}%"
def _dec1(v): return f"{v:.1f}"


FIRST_DAY_NOTE = "First day past the 15% line."

WIDGETS = {w.id: w for w in [
    # CEO
    Widget("orders", "Orders", "orders: COUNT(*) by order_date", trend("orders", _int, 0)),
    Widget("growth", "Growth",
           "app_events: SUM(event_count), event_type = visit",
           trend("visits", lambda v: f"{v:,.0f} visits", 0)),
    Widget("company_news", "Company news", "simulated press items about us", company_news),
    Widget("what_broke", "What broke",
           "checkout_sessions: SUM(completed) / COUNT(*) by session_date",
           trend("completion", _pct1, 1)),
    Widget("revenue_at_risk", "Revenue at risk",
           "(baseline rate x starts - completions) x baseline fee per order", revenue_at_risk),
    Widget("who_owns_it", "Who owns it",
           "fixed map of area to owner; quotes Rina's own board note", who_owns_it),
    # Product
    Widget("adoption", "Adoption", "checkout_sessions join fee_policies: share on Split Fees",
           adoption),
    Widget("seller_satisfaction", "Seller satisfaction", "support_tickets: topic = payout_amount",
           trend("payout_tickets", lambda v: f"{v:.0f} tickets", 0, _dec1)),
    Widget("checkout_funnel", "Checkout funnel",
           "checkout_sessions: share with abandoned_step = payment", checkout_funnel),
    Widget("prd_assumption", "PRD assumption",
           "listings: repriced_at, launch listings; quotes the PRD", prd_assumption),
    # Tech
    Widget("errors", "Errors", "app_events: app_error per 1,000 visits",
           trend("errors_per_1k", _dec1, 1, _dec1)),
    Widget("speed", "Speed",
           "app_events: SUM(avg_load_ms x event_count) / SUM(event_count), event_type = visit",
           trend("speed", lambda v: f"{v:.0f} ms", 0, lambda b: f"{b:.0f}")),
    Widget("releases", "Releases", "checkout_sessions: share on app_version 4.2; fee_policies",
           releases),
    Widget("late_fee_screen", "Late fee screen", "checkout_sessions: completion by app_version",
           late_fee_screen),
    Widget("deferred_fix", "Deferred fix", "quotes the dev doc, RFD-2231", deferred_fix),
    # Marketing
    Widget("rating", "Rating", "app_events: AVG(rating_value), event_type = rating",
           trend("rating", lambda v: f"{v:.2f}", 2, lambda b: f"{b:.2f}")),
    Widget("campaigns", "Campaigns", "users: sign-ups, acquisition_channel = paid_social",
           trend("paid_signups", _int, 0, _dec1)),
    Widget("signups", "Sign-ups", "users: COUNT(*) by signup_date",
           trend("signups", _int, 0, _dec1)),
    Widget("sellers_leaving", "Sellers leaving", "listings: COUNT(*) by delisted_at",
           trend("delisted", _int, 0, _dec1)),
    Widget("campaign_to_pause", "Campaign to pause", "quotes the Keep More campaign document",
           campaign_to_pause),
    # Finance
    Widget("fee_revenue", "Fee revenue", "orders: SUM(buyer_fee + seller_fee)",
           trend("fee_revenue", _usd0, 0)),
    Widget("refunds", "Refunds", "orders: SUM(refund_amount) by refunded_at",
           trend("refunds", _usd0, 0)),
    Widget("data_checks", "Data checks", "completions = orders; every order has a sale payout",
           data_checks),
    Widget("segment_that_dropped", "Segment that dropped",
           "completion by app_version, platform, users.fee_group", segment_that_dropped),
    Widget("payout_per_order", "Payout per order",
           "payouts (sale): AVG(net_amount) by orders.order_date",
           trend("payout_per_order", lambda v: f"${v:,.2f}", 2)),
    Widget("rebate_cost", "Rebate cost", "payouts (rebate): SUM(net_amount) by created_at",
           rebate_cost),
    Widget("flat_conversion", "Flat conversion", "completion vs the model; quotes the fee model",
           flat_conversion),
]}


@dataclass(frozen=True)
class Layout:
    normal: tuple[str, ...]
    alert: tuple[str, ...]
    rollback: str           # raised to the very top during the rollback
    # Normal widgets' order while the alert is on, if it differs. The CEO's
    # company news moves ahead of orders and growth (situation doc, "Widget order").
    break_normal: tuple[str, ...] | None = None


LAYOUTS = {
    "ceo": Layout(("orders", "growth", "company_news"),
                  ("what_broke", "revenue_at_risk", "who_owns_it"), "who_owns_it",
                  break_normal=("company_news", "orders", "growth")),
    "product": Layout(("adoption", "seller_satisfaction"),
                      ("checkout_funnel", "prd_assumption"), "prd_assumption"),
    "tech": Layout(("errors", "speed", "releases"),
                   ("late_fee_screen", "deferred_fix"), "releases"),
    "marketing": Layout(("rating", "campaigns", "signups"),
                        ("sellers_leaving", "campaign_to_pause"), "campaigns"),
    "finance": Layout(("fee_revenue", "refunds", "data_checks"),
                      ("segment_that_dropped", "payout_per_order", "rebate_cost",
                       "flat_conversion"), "rebate_cost"),
}


def widget_order(role: str, day: int) -> list[str]:
    layout = LAYOUTS[role]
    if not breaks.alert_on(day):
        return [*layout.normal, *layout.alert]
    order = [*layout.alert, *(layout.break_normal or layout.normal)]
    rollback = rollback_day()
    if rollback is not None and rollback <= day:
        order = [layout.rollback, *(w for w in order if w != layout.rollback)]
    return order


def _fees2_link(ctx: Ctx) -> dict | None:
    if not ctx.can_read(FEES2_DRAFT):
        return None
    item = _manifest_items()[FEES2_DRAFT]
    link = {"doc_id": FEES2_DRAFT, "title": item["title"], "collection": item["collection"]}
    return {"id": "fees2_link", "title": "Fees 2.0 link",
            "source": f"the Fees 2.0 draft, {FEES2_DRAFT}",
            **_result(None, item["title"], link=link)}


def _add_chunk_ids(widgets: list[dict], scope) -> None:
    """Give each quote the chunk that holds its text, so the source drawer opens the right one."""
    from app.retrieval.scoped import scoped_chunks
    quotes = [w["quote"] for w in widgets if w.get("quote")]
    if not quotes:
        return
    chunks = scoped_chunks(scope)
    for q in quotes:
        mine = [c for c in chunks if (c["metadata"].get("original_document_id") or c["id"]) == q["doc_id"]]
        hit = next((c for c in mine if q["text"][:40] in c["text"]), mine[0] if mine else None)
        if hit:
            q["chunk_id"] = hit["id"]


def dashboard(role: str, member_key: str, day: int) -> dict:
    """The role's dashboard as `member_key` sees it on story day `day`.

    Raises ValueError for an unknown role or day, PermissionError for the
    admin (who has no personal room).
    """
    if role not in LAYOUTS:
        raise ValueError(f"No dashboard for role {role!r}")
    check_day(day)
    scope = visible_scope(member_key, personal_room(member_key), day)
    ctx = Ctx(day=day, visible=scope.collection_ids)
    widgets = []
    link = _fees2_link(ctx)
    if link:
        widgets.append(link)
    for widget_id in widget_order(role, day):
        w = WIDGETS[widget_id]
        widgets.append({"id": w.id, "title": w.title, "source": w.source, **w.compute(ctx)})
    _add_chunk_ids(widgets, scope)
    return {"day": day, "alert": breaks.alert_on(day), "banner": breaks.banner(day),
            "banner_note": FIRST_DAY_NOTE if breaks.first_alert_day(day) else None,
            "widgets": widgets}
