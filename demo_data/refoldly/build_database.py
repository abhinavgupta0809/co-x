"""Build the 8 Refoldly database workbooks. Synthetic data, fixed seed, no network.

Run:  python build_database.py            (writes database/*.xlsx and database/SCHEMA.md)

Story shape (all invented):
  Nov 1-9    Classic fees. Days 3-9 are the baseline.
  Nov 10     Split Fees for everyone. App 4.2 starts a phased release.
  Nov 13     4.2 reaches most buyers. Completion and seller payout per order drop.
  Nov 14-19  Half of buyers (group B) go back to Classic fees.
  Nov 20     Classic fees for everyone, seller rebate issued.
  Nov 21-30  Recovery.
"""
import datetime as dt
import math
import random
from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT = HERE / "database"
SEED = 20261110
R = random.Random(SEED)
Y, M, DAYS = 2026, 11, 30
END = dt.datetime(Y, M, 30, 23, 59, 59)


def day(d):
    return dt.date(Y, M, d)


def per_day(pairs, default=1.0):
    out = {d: default for d in range(1, DAYS + 1)}
    out.update(pairs)
    return out


# ---------------------------------------------------------------- levers
WEEKDAY = [0.97, 0.95, 0.96, 0.98, 1.0, 1.06, 1.10]  # Mon..Sun
DEMAND = per_day({10: 1.06, 11: 1.05, 12: 1.04, 13: 1.10, 14: 0.98, 15: 0.93, 16: 0.91, 17: 0.90, 18: 0.91,
                  19: 0.92, 20: 0.93, 21: 0.95, 22: 0.96, 23: 0.96, 24: 0.97, 25: 0.97, 26: 0.78, 27: 1.22,
                  28: 1.12, 29: 1.08, 30: 1.05})
VISIT_RATIO = per_day({10: 5.4, 11: 5.4, 12: 5.4, 13: 5.8, 14: 5.6, 15: 5.4}, 5.2)
SHARE_42 = per_day({10: 0.04, 11: 0.18, 12: 0.33, 13: 0.72, 14: 0.78, 15: 0.81, 16: 0.83, 17: 0.85, 18: 0.86,
                    19: 0.87, 20: 0.88, 21: 0.89, 22: 0.90, 23: 0.90, 24: 0.91, 25: 0.91, 26: 0.92, 27: 0.92,
                    28: 0.93, 29: 0.93, 30: 0.93}, 0.0)
BASE_COMPLETION = 0.62
COMP_SPLIT = {"4.0": 0.97, "4.1": 0.97, "4.2": 0.70}
COMP_A = per_day({20: .81, 21: .835, 22: .89, 23: .912, 24: .93, 25: .945, 26: .95, 27: .97, 28: .97, 29: .975, 30: .985})
COMP_B = per_day({14: .88, 15: .89, 16: .90, 17: .91, 18: .92, 19: .93, 20: .935, 21: .94, 22: .955, 23: .965,
                  24: .972, 25: .975, 26: .975, 27: .985, 28: .98, 29: .985, 30: .99})
BASE_ITEM = 38.4
PAY_SPLIT = {"4.0": 0.985, "4.1": 0.985, "4.2": 0.72}
PAY_A = per_day({20: .80, 21: .84, 22: .893, 23: .907, 24: .92, 25: .93, 26: .935, 27: .95, 28: .955, 29: .96, 30: .97})
PAY_B = per_day({14: .84, 15: .825, 16: .84, 17: .85, 18: .86, 19: .865, 20: .885, 21: .895, 22: .932, 23: .942,
                 24: .947, 25: .952, 26: .957, 27: .962, 28: .967, 29: .972, 30: .977})
HOURS = [1.2, .7, .4, .3, .3, .5, 1.2, 2.4, 3.2, 3.6, 3.9, 4.3, 5.0, 4.9, 4.4, 4.3, 4.6, 5.2, 6.0, 7.2, 8.0, 7.6, 5.4, 3.0]
REFUND_RATE = per_day({10: .04, 11: .05, 12: .055, 13: .075, 14: .07, 15: .066, 16: .064, 17: .06, 18: .058, 19: .055, 20: .042}, .032)
RATING_MEAN = per_day({10: 4.42, 11: 4.34, 12: 4.22, 13: 3.75, 14: 3.5, 15: 3.4, 16: 3.45, 17: 3.5, 18: 3.5, 19: 3.55,
                       20: 3.7, 21: 3.8, 22: 3.85, 23: 3.95, 24: 4.0, 25: 4.05, 26: 4.1, 27: 4.1, 28: 4.15, 29: 4.2, 30: 4.22}, 4.52)
FEE_TICKETS = per_day({10: 14, 11: 18, 12: 23, 13: 61, 14: 84, 15: 77, 16: 70, 17: 58, 18: 51, 19: 47, 20: 55, 21: 33,
                       22: 24, 23: 19, 24: 15, 25: 12, 26: 8, 27: 10, 28: 9, 29: 8, 30: 8}, 5)
PAYOUT_TICKETS = per_day({11: 8, 12: 11, 13: 21, 14: 33, 15: 36, 16: 34, 17: 29, 18: 24, 19: 22, 20: 38, 21: 30, 22: 18,
                          23: 14, 24: 17, 25: 11}, 6)
DELIST = per_day({13: 95, 14: 140, 15: 150, 16: 120, 17: 100, 18: 85, 19: 75, 20: 50, 21: 30}, 12)
STATES = [("CA", 16), ("NY", 12), ("TX", 10), ("PA", 8), ("FL", 8), ("IL", 7), ("OH", 6), ("WA", 5), ("MA", 5),
          ("GA", 5), ("NC", 4), ("MI", 4), ("CO", 4), ("OR", 3), ("MN", 3)]
CATS = {"tops": (24, .45, 24), "dresses": (46, .5, 16), "denim": (38, .4, 16), "outerwear": (78, .5, 12),
        "shoes": (56, .5, 16), "bags": (82, .6, 8), "kids": (18, .4, 8)}


def wchoice(pairs):
    ks, ws = zip(*pairs)
    return R.choices(ks, ws)[0]


def at(d, hour=None):
    h = R.choices(range(24), HOURS)[0] if hour is None else hour
    return dt.datetime(Y, M, d, h, R.randrange(60), R.randrange(60))


def jit(a):
    return 1 + R.uniform(-a, a)


# ---------------------------------------------------------------- fee_policies
POLICIES = [
    (1, "Classic", 0.15, 0.0, 0.0, "all", dt.date(2026, 1, 5), day(9), "Seller pays 15%. No buyer fee."),
    (2, "Split Fees", 0.10, 0.05, 1.5, "all", day(10), day(13), "Seller pays 10%. Buyer pays 5% plus $1.50."),
    (3, "Split Fees", 0.10, 0.05, 1.5, "A", day(14), day(19), "Group A stays on Split Fees during the half pause."),
    (4, "Classic", 0.15, 0.0, 0.0, "B", day(14), day(19), "Group B goes back to Classic during the half pause."),
    (5, "Classic", 0.15, 0.0, 0.0, "all", day(20), None, "Rolled back for everyone."),
]
POL = {p[0]: p for p in POLICIES}


def policy_for(d, group):
    if d <= 9:
        return 1
    if d <= 13:
        return 2
    if d <= 19:
        return 3 if group == "A" else 4
    return 5


# ---------------------------------------------------------------- users
users = []
N_USERS = 6400
for i in range(1, N_USERS + 1):
    r = R.random()
    is_seller = r < 0.30
    is_buyer = r >= 0.19
    signup = dt.date(2024, 3, 1) + dt.timedelta(days=int(R.betavariate(1.6, 1.0) * 974))
    if signup > dt.date(2026, 10, 31):
        signup = dt.date(2026, 10, 31)
    if R.random() < 0.06:  # joined during the month
        signup = day(R.randint(1, 29))
    tier = wchoice([("casual", 66), ("regular", 26), ("top", 8)]) if is_seller else None
    chan = wchoice([("organic", 38), ("referral", 22), ("paid_social", 20), ("app_store", 14), ("event", 6)])
    users.append([f"U{i:05d}", signup, wchoice(STATES), chan, int(is_buyer), int(is_seller), tier, None,
                  wchoice([("ios", 62), ("android", 38)])])
buyers = [u for u in users if u[4]]
sellers = [u for u in users if u[5]]
order_ = buyers[:]
R.shuffle(order_)
for k, u in enumerate(order_):
    u[7] = "A" if k % 2 == 0 else "B"
update_u = {u[0]: (k + R.random()) / len(buyers) for k, u in enumerate(R.sample(buyers, len(buyers)))}
old40 = {u[0] for u in buyers if R.random() < 0.11}
signup_of = {u[0]: u[1] for u in users}
buyer_w = {u[0]: R.lognormvariate(0, 0.7) for u in buyers}
seller_w = {u[0]: {"casual": 1, "regular": 3.2, "top": 11}[u[6]] * R.lognormvariate(0, .4) for u in sellers}


def version_for(uid, d):
    if d >= 10 and update_u[uid] < SHARE_42[d]:
        return "4.2"
    return "4.0" if uid in old40 and update_u[uid] > 0.5 else "4.1"


# ---------------------------------------------------------------- listings
listings = []  # id, seller, category, condition, original, current, listed_at, repriced_at, status, sold_at, delisted_at
sk, sw = zip(*seller_w.items())


def make_listing(listed_at):
    for _ in range(50):
        s = R.choices(sk, sw)[0]
        if signup_of[s] <= listed_at.date():
            break
    cat = wchoice([(c, v[2]) for c, v in CATS.items()])
    med, sig, _ = CATS[cat]
    price = max(8, round(med * math.exp(R.gauss(0, sig))))
    price = min(price, 260)
    listings.append([f"L{len(listings)+1:05d}", s, cat, wchoice([("new_with_tags", 14), ("excellent", 41), ("good", 36), ("fair", 9)]),
                     float(price), float(price), listed_at, None, "active", None, None])
    return listings[-1]


for _ in range(8200):
    make_listing(dt.datetime(2026, 9, 1) + dt.timedelta(seconds=R.randrange(61 * 86400 - 1)))
n_initial = len(listings)
new_by_day = {}
for d in range(1, DAYS + 1):
    n = int(505 * jit(.06) * (0.80 if 14 <= d <= 19 else 0.9 if d in (13, 20, 21, 22) else 1.0))
    new_by_day[d] = sorted((at(d) for _ in range(n)))

# ---------------------------------------------------------------- sessions, orders
sessions, orders, payouts = [], [], []
active = list(range(n_initial))
bk = [u[0] for u in buyers]
group_of = {u[0]: u[7] for u in buyers}
platform_of = {u[0]: u[8] for u in users}

for d in range(1, DAYS + 1):
    day0 = dt.datetime(Y, M, d)
    # sellers who lower a list price (rare, and it doesn't jump at launch)
    if active:
        rate = 0.0045 if d < 10 else 0.0075 if d <= 19 else 0.005
        for idx in R.sample(active, int(len(active) * rate)):
            L = listings[idx]
            if L[7] is None and L[5] >= 12:
                L[5] = float(round(L[5] * R.uniform(.88, .96)))
                L[7] = at(d, R.randint(0, 5))
    # sellers who pull listings, weighted to pricier items
    for _ in range(min(int(DELIST[d] * jit(.08)), len(active))):
        cand = R.sample(active, min(3, len(active)))
        idx = max(cand, key=lambda j: listings[j][4])
        L = listings[idx]
        L[8], L[10] = "delisted", at(d, R.randint(0, 6))
        active.remove(idx)
    for t in new_by_day[d]:
        make_listing(t)
    today_new = list(range(len(listings) - len(new_by_day[d]), len(listings)))
    pool = active  # new listings become available the next day
    n = round(800 * WEEKDAY[day(d).weekday()] * DEMAND[d] * jit(.015))
    rows = []
    elig = [b for b in bk if signup_of[b] <= day(d)]
    ew = [buyer_w[b] for b in elig]
    for _ in range(n):
        b = R.choices(elig, ew)[0]
        ver, grp = version_for(b, d), group_of[b]
        pid = policy_for(d, grp)
        split = POL[pid][1] == "Split Fees"
        tilt = 2 if (split and ver == "4.2") else 1
        cand = [R.choice(pool) for _ in range(tilt)]
        idx = min(cand, key=lambda j: listings[j][5]) if R.random() < .6 else cand[0]
        t = at(d)
        ratio = min(1.0, max(.6, R.gauss(.88, .08) - (.05 if split and ver == "4.2" else 0)))
        rows.append(dict(buyer=b, ver=ver, grp=grp, pid=pid, idx=idx, t=t, ratio=ratio, done=False))
    # completion by cell
    cells = {}
    for r in rows:
        cells.setdefault((r["pid"], r["ver"], r["grp"] if d >= 14 else "-"), []).append(r)
    djit = jit(.006)
    for (pid, ver, grp), rs in sorted(cells.items()):
        if POL[pid][1] == "Split Fees":
            mult = COMP_SPLIT[ver]
        else:
            mult = {"A": COMP_A, "B": COMP_B}.get(grp, per_day({}))[d]
        want = int(len(rs) * BASE_COMPLETION * mult * djit + R.random())
        split42 = POL[pid][1] == "Split Fees" and ver == "4.2"
        key = {id(r): R.random() + (listings[r["idx"]][5] / 400 if split42 else 0) for r in rs}
        got, used = 0, set()
        for r in sorted(rs, key=lambda r: key[id(r)]):
            if got >= want:
                break
            if listings[r["idx"]][8] != "active":
                alt = R.choice(pool)
                while listings[alt][8] != "active":
                    alt = R.choice(pool)
                r["idx"] = alt
            L = listings[r["idx"]]
            L[8] = "sold"
            L[9] = r["t"] + dt.timedelta(seconds=R.randint(60, 600))
            r["done"] = True
            got += 1
    # prices: scale each cell so mean payout lands near the target
    pjit = jit(.007)
    for (pid, ver, grp), rs in sorted(cells.items()):
        done = [r for r in rs if r["done"]]
        sf = POL[pid][2]
        if POL[pid][1] == "Split Fees":
            mult = PAY_SPLIT[ver]
        else:
            mult = {"A": PAY_A, "B": PAY_B}.get(grp, per_day({}))[d]
        target_item = BASE_ITEM * 0.85 * mult * pjit / (1 - sf)
        raw = [listings[r["idx"]][5] * r["ratio"] for r in done]
        k = target_item / (sum(raw) / len(raw)) if raw else 1.0
        for _ in range(3):  # list price is a ceiling, so nudge k until the mean lands
            got = [min(listings[r["idx"]][5], max(5, listings[r["idx"]][5] * r["ratio"] * k)) for r in done]
            if not got:
                break
            k *= target_item / (sum(got) / len(got))
        for r in rs:
            lp = listings[r["idx"]][5]
            p = min(lp, max(5, lp * r["ratio"] * k))
            r["price"] = float(math.floor(p + R.random()))
            r["price"] = min(r["price"], lp)
    rows.sort(key=lambda r: r["t"])
    sold_idx = set()
    for r in rows:
        pol = POL[r["pid"]]
        split = pol[1] == "Split Fees"
        L = listings[r["idx"]]
        bf = round(pol[3] * r["price"] + pol[4], 2) if split else 0.0
        sid = f"C{len(sessions)+1:05d}"
        step = None
        ct = None
        if r["done"]:
            ct = min(L[9], dt.datetime(Y, M, d, 23, 59, 58))
            L[9] = ct
            sold_idx.add(r["idx"])
        elif split and r["ver"] == "4.2":
            step = wchoice([("cart", 14), ("address", 8), ("payment", 78)])
        elif split:
            step = wchoice([("cart", 44), ("address", 20), ("payment", 36)])
        else:
            step = wchoice([("cart", 45), ("address", 21), ("payment", 34)])
        sessions.append([sid, r["buyer"], L[0], r["pid"], r["t"], day(d), r["ver"], platform_of[r["buyer"]],
                         r["price"], bf, int(r["done"]), ct, step])
        if r["done"]:
            oid = f"O{len(orders)+1:05d}"
            s_fee = round(pol[2] * r["price"], 2)
            refund, rt, reason, status = 0.0, None, None, "complete"
            rr = REFUND_RATE[d] if split else (0.032 if d < 20 else (REFUND_RATE[d] + .032) / 2)
            if R.random() < rr:
                cand_t = ct + dt.timedelta(days=R.choice([2, 3, 3, 4, 5]), hours=R.randint(0, 9))
                if cand_t <= END:
                    refund, rt, status = round(r["price"] + bf, 2), cand_t, "refunded"
                    reason = wchoice([("not_as_described", 30), ("never_arrived", 22), ("buyer_cancelled", 18),
                                      ("fee_complaint", 48 if split else 2), ("damaged", 12)])
            orders.append([oid, sid, r["buyer"], L[1], L[0], r["pid"], ct, day(d), r["price"], bf, s_fee,
                           round(r["price"] + bf, 2), status, refund, rt, reason])
            paid = ct + dt.timedelta(days=R.choice([3, 4, 5]), hours=R.randint(0, 6))
            ok = paid <= END
            st = "reversed" if status == "refunded" else ("paid" if ok else "scheduled")
            payouts.append([None, oid, L[1], "sale", r["price"], s_fee, round(r["price"] - s_fee, 2), ct,
                            paid if ok and st == "paid" else None, st])
    active = [j for j in pool if listings[j][8] == "active"] + today_new

# rebate: $3.00 for each Split Fees sale not already refunded when the batch ran
batch = dt.datetime(Y, M, 20, 15, 30)
n_reb = 0
for o in orders:
    if POL[o[5]][1] == "Split Fees" and not (o[14] and o[14] <= batch):
        created = batch + dt.timedelta(seconds=n_reb)
        paid = dt.datetime(Y, M, 24, 9, 0) + dt.timedelta(seconds=n_reb)
        payouts.append([None, o[0], o[3], "rebate", 3.0, 0.0, 3.0, created, paid, "paid"])
        n_reb += 1
payouts.sort(key=lambda p: p[7])
for k, p in enumerate(payouts, 1):
    p[0] = f"P{k:05d}"

# ---------------------------------------------------------------- tickets
orders_by_day = {}
for o in orders:
    orders_by_day.setdefault(o[7].day, []).append(o)
tickets = []
OTHER = [("item_not_received", 9), ("item_not_as_described", 8), ("account_access", 6), ("app_bug", 6), ("listing_help", 7), ("shipping_label", 6)]
seller_ids = [s[0] for s in sellers]
for d in range(1, DAYS + 1):
    plan = [("fees_and_charges", FEE_TICKETS[d]), ("payout_amount", PAYOUT_TICKETS[d])]
    for tp, m in OTHER:
        mm = m * (2.6 if tp == "app_bug" and d == 7 else 1.5 if tp == "app_bug" and 13 <= d <= 15 else 1)
        plan.append((tp, mm))
    rows = []
    for tp, m in plan:
        for _ in range(max(0, round(m * jit(.12)))):
            t = at(d)
            uid, oid = None, None
            pool_o = orders_by_day[d] if R.random() < .6 or d == 1 else orders_by_day[d - 1]
            o = R.choice([x for x in pool_o if x[6] <= t] or orders_by_day.get(d - 1, pool_o))
            if tp in ("payout_amount", "listing_help", "shipping_label"):
                uid = o[3] if tp == "payout_amount" else R.choice([s for s in R.sample(seller_ids, 5) if signup_of[s] <= day(d)] or [o[3]])
                oid = o[0] if tp == "payout_amount" else None
            elif tp in ("account_access", "app_bug"):
                uid = R.choice([b for b in R.sample(bk, 5) if signup_of[b] <= day(d)] or [o[2]])
            else:
                uid, oid = o[2], o[0]
                if tp == "fees_and_charges" and R.random() < .25:
                    uid = o[3]
            if o[6] > t and oid:
                t = min(o[6] + dt.timedelta(minutes=R.randint(2, 50)), dt.datetime(Y, M, d, 23, 59, 30))
            busy = 13 <= d <= 21
            first = t + dt.timedelta(minutes=int(R.lognormvariate(4.1 + (.9 if busy else 0), .6)))
            solved = first + dt.timedelta(hours=R.lognormvariate(1.9 + (.5 if busy else 0), .7))
            first = first if first <= END else None
            solved = solved if first and solved <= END else None
            base = 4.3 - (1.2 if tp in ("fees_and_charges", "payout_amount") and 10 <= d <= 21 else 0)
            csat = max(1, min(5, round(R.gauss(base, .9)))) if solved and R.random() < .42 else None
            rows.append([t, uid, oid, tp, wchoice([("in_app", 60), ("email", 30), ("social", 10)]), first, solved,
                         "solved" if solved else "open", csat])
    rows.sort(key=lambda r: r[0])
    for r in rows:
        tickets.append([f"T{len(tickets)+1:04d}", r[1], r[2], r[3], r[4], r[0], r[0].date(), r[5], r[6], r[7], r[8]])

# ---------------------------------------------------------------- app_events (hourly rollups plus single ratings)
events = []
starts = {}
for s in sessions:
    starts[s[5].day] = starts.get(s[5].day, 0) + 1
tot_h = sum(HOURS)
for d in range(1, DAYS + 1):
    visits = starts[d] * VISIT_RATIO[d] * jit(.015)
    s42 = SHARE_42[d]
    s40 = .055 * (1 - s42)
    shares = {"4.2": s42, "4.0": s40, "4.1": 1 - s42 - s40}
    day_rows = []
    for h in range(24):
        for ver, sh in shares.items():
            for plat, ps in (("ios", .62), ("android", .38)):
                v = visits * HOURS[h] / tot_h * sh * ps * jit(.10)
                v = int(v + R.random())
                if v <= 0:
                    continue
                day_rows.append([dt.datetime(Y, M, d, h), "visit", ver, plat, "none", v, None])
                codes = {"network_timeout": .013, "image_upload_failed": .006, "search_failed": .005, "cart_refresh_failed": .004}
                if d == 7 and 9 <= h <= 14:
                    codes["image_upload_failed"] = .085
                if ver == "4.2":
                    codes["cart_refresh_failed"] = .007
                for c, p in codes.items():
                    k = sum(1 for _ in range(v) if R.random() < p) if v < 400 else int(v * p * jit(.2))
                    if k:
                        day_rows.append([dt.datetime(Y, M, d, h), "app_error", ver, plat, c, k, None])
    for _ in range(max(12, int(30 * jit(.2) * (1.9 if 13 <= d <= 18 else 1)))):
        t = at(d)
        m = RATING_MEAN[d]
        rv = None
        p1 = max(.02, min(.5, (4.75 - m) / 3.4))
        u = R.random()
        rv = 1 if u < p1 * .75 else 2 if u < p1 else 3 if u < p1 + .06 else 4 if u < p1 + .06 + .14 else 5
        ver = R.choices(list(shares), list(shares.values()))[0]
        day_rows.append([t, "rating", ver, wchoice([("ios", 70), ("android", 30)]), "none", 1, rv])
    day_rows.sort(key=lambda r: (r[0], r[1], r[2], r[3], r[4]))
    for r in day_rows:
        events.append([f"E{len(events)+1:05d}", r[0], r[0].date(), *r[1:]])

# Added later from separate random streams, so nothing above moves.
R2 = random.Random(SEED + 1)
for e in events:
    ms = None
    if e[3] == "visit":
        base = {"ios": 760, "android": 930}[e[5]] + {"4.0": 40, "4.1": 0, "4.2": -35}[e[4]]
        ms = round(base * (1 + .05 * (HOURS[e[1].hour] - 4) / 4) * R2.uniform(.95, 1.05))
    e.append(ms)
R3 = random.Random(SEED + 2)
for k in range(7):  # sign-ups on Nov 30, after the last buyer and seller used above
    seller, n = k in (2, 5), len(users) + 1
    users.append([f"U{n:05d}", day(30), R3.choice(["CA", "NY", "TX", "PA", "OH", "IL"]),
                  R3.choice(["organic", "organic", "referral", "paid_social", "app_store"]), int(k != 5), int(seller),
                  "casual" if seller else None, None if k == 5 else "AB"[k % 2], R3.choice(["ios", "ios", "android"])])

# ---------------------------------------------------------------- schema and writing
T, I, F, D, DT = "text", "integer", "real", "date", "datetime"
SCHEMA = {
    "fee_policies": ("Which fee rules applied, to whom, and when. One row per policy period.", [
        ("policy_id", I, "PK", "Policy period id", "1 to 5"),
        ("policy_name", T, "", "Fee structure in force", "Classic, Split Fees"),
        ("seller_fee_pct", F, "", "Share of item price the seller pays", "0.15 or 0.10"),
        ("buyer_fee_pct", F, "", "Share of item price the buyer pays on top", "0 or 0.05"),
        ("buyer_fee_flat", F, "", "Flat dollars the buyer pays on top", "0 or 1.50"),
        ("applies_to_group", T, "", "Buyers covered; joins to users.fee_group", "all, A, B"),
        ("starts_on", D, "", "First day in force", ""),
        ("ends_on", D, "", "Last day in force, empty if still in force", "nullable"),
        ("note", T, "", "Plain description", "")]),
    "users": ("Buyers and sellers. One person can be both.", [
        ("user_id", T, "PK", "User id", "U00001 style"),
        ("signup_date", D, "", "Date the account was made", ""),
        ("state", T, "", "US state", "two letters"),
        ("acquisition_channel", T, "", "How they found us", "organic, referral, paid_social, app_store, event"),
        ("is_buyer", I, "", "1 if they buy", "0, 1"),
        ("is_seller", I, "", "1 if they sell", "0, 1"),
        ("seller_tier", T, "", "Seller size, empty for non-sellers", "casual, regular, top"),
        ("fee_group", T, "", "Half-pause group for buyers. B was paused Nov 14 to 19, A stayed live.", "A, B, nullable"),
        ("platform", T, "", "Phone platform", "ios, android")]),
    "listings": ("One row per item for sale. Each item sells at most once.", [
        ("listing_id", T, "PK", "Listing id", "L00001 style"),
        ("seller_id", T, "FK users.user_id", "Who listed it", ""),
        ("category", T, "", "Item type", ", ".join(CATS)),
        ("item_condition", T, "", "Condition", "new_with_tags, excellent, good, fair"),
        ("original_list_price", F, "", "Asking price when listed, dollars", ""),
        ("list_price", F, "", "Current asking price, dollars", ""),
        ("listed_at", DT, "", "When it was listed", ""),
        ("repriced_at", DT, "", "When the asking price was lowered, empty if never", "nullable"),
        ("status", T, "", "State at the end of Nov 30", "active, sold, delisted"),
        ("sold_at", DT, "", "When it sold", "nullable"),
        ("delisted_at", DT, "", "When the seller pulled it", "nullable")]),
    "checkout_sessions": ("One row per checkout start. A row with completed = 1 has an order.", [
        ("session_id", T, "PK", "Checkout id", "C00001 style"),
        ("buyer_id", T, "FK users.user_id", "Who started it", ""),
        ("listing_id", T, "FK listings.listing_id", "Item in the cart", ""),
        ("policy_id", I, "FK fee_policies.policy_id", "Fee rules at that moment", ""),
        ("started_at", DT, "", "Start time, New York", ""),
        ("session_date", D, "", "Start date", "2026-11-01 to 2026-11-30"),
        ("app_version", T, "", "App version", "4.0, 4.1, 4.2"),
        ("platform", T, "", "Phone platform", "ios, android"),
        ("item_price", F, "", "Agreed item price in the cart, dollars", ""),
        ("buyer_fee", F, "", "Buyer fee for this cart, dollars", "0 under Classic"),
        ("completed", I, "", "1 if paid", "0, 1"),
        ("completed_at", DT, "", "When paid", "nullable"),
        ("abandoned_step", T, "", "Step where the buyer left, empty if paid", "cart, address, payment, nullable")]),
    "orders": ("One row per paid checkout.", [
        ("order_id", T, "PK", "Order id", "O00001 style"),
        ("session_id", T, "FK checkout_sessions.session_id", "Checkout it came from", "unique"),
        ("buyer_id", T, "FK users.user_id", "Buyer", ""),
        ("seller_id", T, "FK users.user_id", "Seller", ""),
        ("listing_id", T, "FK listings.listing_id", "Item sold", "unique"),
        ("policy_id", I, "FK fee_policies.policy_id", "Fee rules charged", ""),
        ("ordered_at", DT, "", "Paid time, New York", ""),
        ("order_date", D, "", "Paid date", ""),
        ("item_price", F, "", "Agreed item price, dollars", ""),
        ("buyer_fee", F, "", "Fee the buyer paid, dollars", ""),
        ("seller_fee", F, "", "Fee the seller paid, dollars", ""),
        ("buyer_total", F, "", "item_price plus buyer_fee, shipping not included", ""),
        ("order_status", T, "", "State at the end of Nov 30", "complete, refunded"),
        ("refund_amount", F, "", "Dollars refunded, 0 if none", ""),
        ("refunded_at", DT, "", "When refunded", "nullable"),
        ("refund_reason", T, "", "Why", "not_as_described, never_arrived, buyer_cancelled, fee_complaint, damaged, nullable")]),
    "payouts": ("Money owed to sellers. One sale row per order, plus one rebate row per Split Fees order not refunded by the Nov 20 batch.", [
        ("payout_id", T, "PK", "Payout id", "P00001 style"),
        ("order_id", T, "FK orders.order_id", "Order it belongs to", ""),
        ("seller_id", T, "FK users.user_id", "Who gets paid", ""),
        ("payout_type", T, "", "Use sale for payout per order. Rebates are separate.", "sale, rebate"),
        ("gross_amount", F, "", "Item price, or rebate amount", ""),
        ("seller_fee", F, "", "Fee taken out", ""),
        ("net_amount", F, "", "gross_amount minus seller_fee", ""),
        ("created_at", DT, "", "When the payout was recorded", ""),
        ("paid_at", DT, "", "When the money left", "nullable"),
        ("status", T, "", "State at the end of Nov 30", "paid, scheduled, reversed")]),
    "support_tickets": ("One row per support ticket.", [
        ("ticket_id", T, "PK", "Ticket id", "T0001 style"),
        ("user_id", T, "FK users.user_id", "Who wrote in", ""),
        ("order_id", T, "FK orders.order_id", "Related order, if any", "nullable"),
        ("topic", T, "", "Topic tag", "fees_and_charges, payout_amount, " + ", ".join(t for t, _ in OTHER)),
        ("channel", T, "", "How it came in", "in_app, email, social"),
        ("opened_at", DT, "", "Open time, New York", ""),
        ("opened_date", D, "", "Open date", ""),
        ("first_response_at", DT, "", "First human reply", "nullable"),
        ("solved_at", DT, "", "When solved", "nullable"),
        ("status", T, "", "State at the end of Nov 30", "open, solved"),
        ("csat", I, "", "Score from 1 to 5", "nullable")]),
    "app_events": ("App telemetry. Visits and errors are hourly counts, ratings are single rows.", [
        ("event_id", T, "PK", "Event row id", "E00001 style"),
        ("event_at", DT, "", "Hour start for counts, exact time for ratings", ""),
        ("event_date", D, "", "Date", ""),
        ("event_type", T, "", "What was counted", "visit, app_error, rating"),
        ("app_version", T, "", "App version", "4.0, 4.1, 4.2"),
        ("platform", T, "", "Phone platform", "ios, android"),
        ("error_code", T, "", "Error type, none for visits and ratings", "network_timeout, image_upload_failed, search_failed, cart_refresh_failed, none"),
        ("event_count", I, "", "How many. Always SUM this, don't count rows.", ""),
        ("rating_value", I, "", "Stars, only for ratings", "1 to 5, nullable"),
        ("avg_load_ms", I, "", "Average screen load in that hour, milliseconds, only for visits. Weight by event_count.", "nullable")]),
}
DATA = {"fee_policies": POLICIES, "users": users, "listings": listings, "checkout_sessions": sessions, "orders": orders,
        "payouts": payouts, "support_tickets": tickets, "app_events": events}


def write_book(name):
    desc, cols = SCHEMA[name]
    wb = xlsxwriter.Workbook(OUT / f"{name}.xlsx")
    wb.set_properties({"title": f"Refoldly {name} (Synthetic)", "comments": "Synthetic data. Refoldly is fictional.",
                       "author": "Refoldly data team (synthetic)", "created": dt.datetime(2026, 11, 30, 23, 59)})
    hdr = wb.add_format({"bold": True, "bg_color": "#E7EEF4", "bottom": 1})
    f = {D: wb.add_format({"num_format": "yyyy-mm-dd"}), DT: wb.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
         F: wb.add_format({"num_format": "0.00"}), T: None, I: None}
    ws = wb.add_worksheet(name)
    ws.set_header("&CSynthetic data. Refoldly is fictional.")
    ws.freeze_panes(1, 0)
    for c, (cn, ty, *_rest) in enumerate(cols):
        ws.write(0, c, cn, hdr)
        ws.set_column(c, c, {DT: 19, D: 12, T: 16}.get(ty, 11))
    for r, row in enumerate(DATA[name], 1):
        for c, (v, col) in enumerate(zip(row, cols)):
            if v is None:
                continue
            if col[1] == DT:
                ws.write_datetime(r, c, v, f[DT])
            elif col[1] == D:
                ws.write_datetime(r, c, dt.datetime(v.year, v.month, v.day), f[D])
            elif col[1] == T:
                ws.write_string(r, c, v)
            else:
                ws.write_number(r, c, v, f[col[1]])
    ws.autofilter(0, 0, len(DATA[name]), len(cols) - 1)
    s = wb.add_worksheet("schema")
    s.set_header("&CSynthetic data. Refoldly is fictional.")
    for c, h in enumerate(["column", "type", "key", "description", "allowed_values"]):
        s.write(0, c, h, hdr)
    for r, col in enumerate(cols, 1):
        for c, v in enumerate(col):
            s.write_string(r, c, v)
    s.write_string(len(cols) + 2, 0, "Synthetic data. Refoldly is a fictional company.")
    s.set_column(0, 0, 22); s.set_column(1, 2, 26); s.set_column(3, 4, 60)
    wb.close()


def write_schema_md():
    L = ["# Refoldly database schema (Synthetic)", "",
         "Eight tables, one workbook each. All times are America/New_York. Story day N is November N, 2026.", "",
         "Each workbook has the data on the first sheet and a `schema` sheet with the same column notes.", "",
         "## Joins", "",
         "| From | To | Meaning |", "|---|---|---|"]
    for t, (_, cols) in SCHEMA.items():
        for cn, ty, k, de, al in cols:
            if k.startswith("FK"):
                L.append(f"| {t}.{cn} | {k[3:]} | {de} |")
    L += ["", "Two joins aren't ids: `users.fee_group` matches `fee_policies.applies_to_group` when the group is A or B, and a date falls inside `starts_on` to `ends_on`.",
          "", "## How the main numbers are defined", "",
          "| Metric | Definition |", "|---|---|",
          "| Visits | SUM(event_count) in app_events where event_type = 'visit' |",
          "| Checkout starts | Rows in checkout_sessions |",
          "| Checkout completions | Rows with completed = 1, by session_date |",
          "| Checkout completion rate | completions / starts, same session_date |",
          "| Item price | AVG(orders.item_price) by order_date |",
          "| Seller payout per order | AVG(payouts.net_amount) where payout_type = 'sale', by orders.order_date. Refunds and rebates don't change it. |",
          "| Fee revenue | SUM(orders.buyer_fee + orders.seller_fee) by order_date, before refunds and rebates |",
          "| Refunds | SUM(orders.refund_amount) by refunded_at date |",
          "| Tickets by topic | Rows in support_tickets by opened_date and topic |",
          "| App errors | SUM(event_count) where event_type = 'app_error' |",
          "| Rating | AVG(rating_value) where event_type = 'rating' |",
          "| Speed | SUM(avg_load_ms * event_count) / SUM(event_count) where event_type = 'visit' |",
          "| Sign-ups | Rows in users by signup_date, split by is_buyer and is_seller |", "",
          "Baseline is the mean of the seven daily values for November 3 to 9. Checkout completion is the only alert. It turns on the first day completion is at least 15% below baseline and off on the second day in a row it's within 10%. Seller payout per order is shown as an effect and triggers nothing.", "",
          "`order_status`, payout `status` and listing `status` show the state at the end of November 30. For an earlier day, use the timestamps.", ""]
    for t, (desc, cols) in SCHEMA.items():
        L += [f"## {t}", "", f"{desc} {len(DATA[t]):,} rows.", "", "| Column | Type | Key | Description | Allowed values |", "|---|---|---|---|---|"]
        L += [f"| {c} | {ty} | {k} | {de} | {al} |" for c, ty, k, de, al in cols]
        L.append("")
    (OUT / "SCHEMA.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name in SCHEMA:
        write_book(name)
        print(f"{name}: {len(DATA[name]):,} rows")
    write_schema_md()
