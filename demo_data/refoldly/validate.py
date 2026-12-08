"""Check the whole Refoldly dataset. Synthetic data. Exits 1 if anything fails.

Run:  python validate.py
"""
import datetime as dt
import json
import re
import sqlite3
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import load_sqlite  # noqa: E402
import metrics  # noqa: E402

fails, passes = [], []


def check(name, problems, info=""):
    problems = [problems] if isinstance(problems, str) else list(problems)
    if problems:
        fails.append(name)
        print(f"FAIL  {name}: {len(problems)} problem(s)")
        for p in problems[:12]:
            print("        ", p)
    else:
        passes.append(name)
        print(f"ok    {name}{'  ' + info if info else ''}")


man = json.loads((HERE / "manifest.json").read_text())
items = {i["id"]: i for i in man["items"]}
emails = json.loads((HERE / "emails.json").read_text())
slack = json.loads((HERE / "slack_messages.json").read_text())
key = json.loads((HERE / "answer_key.json").read_text())

# ---------------------------------------------------------------- read text of every item
def docx_text(p):
    from docx import Document
    d = Document(p)
    out = [x.text for x in d.paragraphs]
    out += [c.text for t in d.tables for r in t.rows for c in r.cells]
    for s in d.sections:
        out += [x.text for x in s.header.paragraphs] + [x.text for x in s.footer.paragraphs]
    return "\n".join(out)


def pdf_text(p):
    import pymupdf
    with pymupdf.open(p) as d:
        return "\n".join(pg.get_text() for pg in d)


def xlsx_text(p):
    wb = load_workbook(p, data_only=True)
    out = []
    for ws in wb:
        out += [ws.oddHeader.center.text or "", ws.title]
        for r in ws.iter_rows(values_only=True):
            out += [str(v) for v in r if isinstance(v, str)]
    return "\n".join(out)


READ = {".docx": docx_text, ".pdf": pdf_text, ".xlsx": xlsx_text, ".txt": lambda p: p.read_text()}
text, bad_open = {}, []
for e in emails:
    text[e["id"]] = e["subject"] + "\n" + e["body"]
for s in slack:
    text[s["id"]] = s["text"]
for i in items.values():
    if i["type"] in ("meeting", "document"):
        p = HERE / i["file"]
        try:
            text[i["id"]] = READ[p.suffix](p)
        except Exception as ex:  # noqa: BLE001
            bad_open.append(f"{p.name}: {ex}")
            text[i["id"]] = ""
flat = {k: re.sub(r"\s+", " ", v) for k, v in text.items()}
check("every document, meeting and workbook opens", bad_open, f"{len(text)} items read")

# ---------------------------------------------------------------- counts and shape
n = lambda t: sum(i["type"] == t for i in items.values())
want = {"email": 50, "meeting": 20, "slack_message": 100, "document": 20}
check("exact counts", [f"{t}: {n(t)} not {w}" for t, w in want.items() if n(t) != w]
      + [f"emails.json {len(emails)}"] * (len(emails) != 50) + [f"slack {len(slack)}"] * (len(slack) != 100)
      + [f"meetings {len(list((HERE/'meetings').glob('*.txt')))}"] * (len(list((HERE / "meetings").glob("*.txt"))) != 20)
      + [f"documents {len(list((HERE/'documents').iterdir()))}"] * (len(list((HERE / "documents").iterdir())) != 20)
      + [f"database {len(list((HERE/'database').glob('*.xlsx')))}"] * (len(list((HERE / "database").glob("*.xlsx"))) != 8)
      + ["questions"] * (len(key["questions"]) != 15) + ["duplicate ids"] * (len(items) != len(man["items"])), "50 / 20 / 100 / 20, 8 tables, 15 questions")
cols = {c["id"]: c for c in man["collections"]}
p = []
for i in items.values():
    for f in ("id", "type", "file", "author", "owner", "collection", "level", "day", "topics"):
        if not i.get(f):
            p.append(f"{i['id']} missing {f}")
    if i.get("synthetic") is not True:
        p.append(f"{i['id']} not marked synthetic")
    c = cols[i["collection"]]
    if c["owner"] != i["owner"] or c["starting_level"] != i["level"]:
        p.append(f"{i['id']} owner or level differs from its collection")
    if not (HERE / i["file"]).exists():
        p.append(f"{i['file']} missing")
    if i.get("outcome") and (i["outcome"] not in ("worked", "failed", "reversed", "ignored") or i["outcome_day"] < i["day"]):
        p.append(f"{i['id']} outcome")
for r in emails + slack:
    m = items[r["id"]]
    if (r["owner"], r["collection"], r["level"], r["day"], r["timestamp"]) != (m["owner"], m["collection"], m["level"], m["day"], m["timestamp"]):
        p.append(f"{r['id']} differs from manifest")
for e in emails:
    if set(e) < {"id", "from", "to", "subject", "timestamp", "body"}:
        p.append(e["id"])
    p += [f"{e['id']} address {a}" for a in [e["from"]] + e["to"] + e["cc"] if not a.endswith("@refoldly.example")]
for s in slack:
    if set(s) < {"id", "channel", "author", "timestamp", "text", "thread_id"}:
        p.append(s["id"])
p += [f"empty collection {c}" for c in cols if not any(i["collection"] == c for i in items.values())]
for persona in [x["name"] for x in man["people"] if x["persona"]]:
    for lv, cap in (("private", 1), ("off", 1)):
        k = sum(1 for i in items.values() if i["owner"] == persona and i["level"] == lv and not cols[i["collection"]]["clue"])
        if k != cap:
            p.append(f"{persona} has {k} {lv} items, expected {cap}")
check("manifest complete and consistent", p)
p = [i for i in text if "—" in text[i] or "–" in text[i]]
check("no em or en dashes", p)
p = [f"{i['id']} has no Synthetic mark" for i in items.values() if i["type"] in ("meeting", "document") and "ynthetic" not in text[i["id"]]]
for f in list((HERE / "database").glob("*.xlsx")):
    wb = load_workbook(f)
    p += [f"{f.name}/{ws.title}" for ws in wb if "Synthetic" not in (ws.oddHeader.center.text or "")]
p += [f.name for f in list((HERE / "queries").glob("*.sql")) + [HERE / "README.md", HERE / "database/SCHEMA.md"] if "ynthetic" not in f.read_text()]
check("every file is marked Synthetic", p)
wc = {i["id"]: len(text[i["id"]].split()) for i in items.values() if i["type"] == "meeting"}
check("transcripts are 400 to 900 words", [f"{k}: {v}" for k, v in wc.items() if not 400 <= v <= 900], f"min {min(wc.values())}, max {max(wc.values())}")
grams = {k: {tuple(w[j:j + 6]) for j in range(len(w) - 5)} for k, v in flat.items()
         if items[k]["type"] != "document" for w in [re.sub(r"[^\w ]", "", v.lower()).split()] if len(w) > 25}
ks = sorted(grams)
p = []
for a in range(len(ks)):
    for b in range(a + 1, len(ks)):
        A, B = grams[ks[a]], grams[ks[b]]
        o = len(A & B) / min(len(A), len(B))
        if o > 0.15:
            p.append(f"{ks[a]} and {ks[b]} share {o:.0%} of six-word runs")
check("no template-like repeats between items", p)

# ---------------------------------------------------------------- database
tmp = Path(tempfile.mkdtemp(prefix="refoldly_val_"))
DB = sqlite3.connect(load_sqlite.load(tmp / "rf.sqlite"))
one = lambda q: DB.execute(q).fetchone()[0]
p = [str(r) for r in DB.execute("PRAGMA foreign_key_check").fetchall()[:5]]
fk = 0
for t in load_sqlite.TABLES:
    for r in DB.execute(f"PRAGMA foreign_key_list({t})").fetchall():
        fk += 1
        matched = one(f"SELECT COUNT(*) FROM {t} a JOIN {r[2]} b ON a.{r[3]} = b.{r[4]}")
        nonnull = one(f"SELECT COUNT({r[3]}) FROM {t}")
        if matched != nonnull or not matched:
            p.append(f"{t}.{r[3]}: {matched} of {nonnull} join")
check("foreign keys join", p, f"{fk} keys, every non-empty value joins")
RULES = {
    "order buyer or listing differs from its checkout": "SELECT COUNT(*) FROM orders o JOIN checkout_sessions c USING(session_id) WHERE o.buyer_id<>c.buyer_id OR o.listing_id<>c.listing_id OR o.item_price<>c.item_price OR o.policy_id<>c.policy_id OR c.completed<>1 OR o.ordered_at<>c.completed_at",
    "order seller differs from listing seller": "SELECT COUNT(*) FROM orders o JOIN listings l USING(listing_id) WHERE o.seller_id<>l.seller_id OR l.status<>'sold' OR l.sold_at<>o.ordered_at",
    "completed checkout without an order": "SELECT COUNT(*) FROM checkout_sessions c LEFT JOIN orders o USING(session_id) WHERE (c.completed=1)<>(o.order_id IS NOT NULL)",
    "listing sold twice": "SELECT COUNT(*) FROM (SELECT listing_id FROM orders GROUP BY 1 HAVING COUNT(*)>1)",
    "order without exactly one sale payout": "SELECT COUNT(*) FROM orders o WHERE (SELECT COUNT(*) FROM payouts p WHERE p.order_id=o.order_id AND payout_type='sale')<>1",
    "fee math": "SELECT COUNT(*) FROM orders o JOIN fee_policies f USING(policy_id) WHERE ABS(o.seller_fee-o.item_price*f.seller_fee_pct)>0.0051 OR ABS(o.buyer_fee-(o.item_price*f.buyer_fee_pct+f.buyer_fee_flat))>0.0051",
    "payout math": "SELECT COUNT(*) FROM payouts WHERE ABS(net_amount-(gross_amount-seller_fee))>0.001",
    "policy wrong for day or group": "SELECT COUNT(*) FROM checkout_sessions c JOIN users u ON u.user_id=c.buyer_id JOIN fee_policies f USING(policy_id) WHERE c.session_date<f.starts_on OR (f.ends_on IS NOT NULL AND c.session_date>f.ends_on) OR (f.applies_to_group<>'all' AND f.applies_to_group<>u.fee_group)",
    "item price above list price": "SELECT COUNT(*) FROM orders o JOIN listings l USING(listing_id) WHERE o.item_price>l.original_list_price",
    "checkout before listing or after delisting": "SELECT COUNT(*) FROM checkout_sessions c JOIN listings l USING(listing_id) WHERE c.started_at<l.listed_at OR (l.delisted_at IS NOT NULL AND date(l.delisted_at)<c.session_date)",
    "checkout before signup": "SELECT COUNT(*) FROM checkout_sessions c JOIN users u ON u.user_id=c.buyer_id WHERE c.session_date<u.signup_date",
    "buyer isn't a buyer, seller isn't a seller": "SELECT (SELECT COUNT(*) FROM checkout_sessions c JOIN users u ON u.user_id=c.buyer_id WHERE is_buyer=0)+(SELECT COUNT(*) FROM listings l JOIN users u ON u.user_id=l.seller_id WHERE is_seller=0)",
    "refund or payment before the order": "SELECT (SELECT COUNT(*) FROM orders WHERE refunded_at<ordered_at)+(SELECT COUNT(*) FROM payouts p JOIN orders o USING(order_id) WHERE p.paid_at<o.ordered_at OR p.created_at<o.ordered_at)",
    "rebate not on a Split Fees order": "SELECT COUNT(*) FROM payouts p JOIN orders o USING(order_id) JOIN fee_policies f USING(policy_id) WHERE payout_type='rebate' AND (policy_name<>'Split Fees' OR net_amount<>3)",
    "ticket before its order": "SELECT COUNT(*) FROM support_tickets t JOIN orders o USING(order_id) WHERE t.opened_at<o.ordered_at",
    "abandoned step wrong": "SELECT COUNT(*) FROM checkout_sessions WHERE (completed=1)<>(abandoned_step IS NULL)",
    "fee group missing": "SELECT COUNT(*) FROM users WHERE (is_buyer=1)<>(fee_group IS NOT NULL)",
}
check("database rules", [f"{k}: {one(q)}" for k, q in RULES.items() if one(q)], f"{len(RULES)} rules")
p, rows = [], {}
for t in load_sqlite.TABLES:
    rows[t] = one(f"SELECT COUNT(*) FROM {t}")
    for c in DB.execute(f"PRAGMA table_info({t})").fetchall():
        if re.search(r"(_at|_date|_on)$", c[1]):
            hi = one(f"SELECT MAX({c[1]}) FROM {t}")
            if hi and hi > "2026-11-30 23:59:59":
                p.append(f"{t}.{c[1]} {hi}")
check("no database date after day 30", p)
check("table sizes", [f"{t} {k}" for t, k in rows.items() if k > 25000], ", ".join(f"{t} {k:,}" for t, k in rows.items()))
p = []
for f in (HERE / "database").glob("*.xlsx"):
    sch = [r for r in load_workbook(f)["schema"].iter_rows(min_row=1, values_only=True)]
    if list(sch[0][:5]) != ["column", "type", "key", "description", "allowed_values"]:
        p.append(f.name)
    if any(not re.fullmatch(r"[a-z][a-z0-9_]*", r[0]) for r in sch[1:] if r[0] and r[1]):
        p.append(f"{f.name} header case")
check("schema sheets", p)

# ---------------------------------------------------------------- break rule straight from the Excel rows
def sheet_rows(t):
    it = load_workbook(HERE / "database" / f"{t}.xlsx", read_only=True)[t].iter_rows(values_only=True)
    h = next(it)
    for r in it:
        yield dict(zip(h, r))


st, dn, pay, cnt, day_of = defaultdict(int), defaultdict(int), defaultdict(float), defaultdict(int), {}
for r in sheet_rows("checkout_sessions"):
    st[r["session_date"].day] += 1
    dn[r["session_date"].day] += r["completed"]
for r in sheet_rows("orders"):
    day_of[r["order_id"]] = r["order_date"].day
for r in sheet_rows("payouts"):
    if r["payout_type"] == "sale":
        pay[day_of[r["order_id"]]] += r["net_amount"]
        cnt[day_of[r["order_id"]]] += 1
series = {"checkout completion": {d: dn[d] / st[d] for d in range(1, 31)}, "seller payout per order": {d: pay[d] / cnt[d] for d in range(1, 31)}}


def alert_days(s):
    base = sum(s[d] for d in range(3, 10)) / 7
    on, streak, out = False, 0, []
    for d in range(1, 31):
        ratio = s[d] / base
        if not on and ratio <= 0.85:
            on, streak = True, 0
        elif on:
            streak = streak + 1 if ratio >= 0.90 else 0
            if streak == 2:
                on = False
        if on:
            out.append(d)
    return base, out


cs, ps, p = series["checkout completion"], series["seller payout per order"], []
cbase, days = alert_days(cs)
pbase = sum(ps[d] for d in range(3, 10)) / 7
if days != list(range(13, 23)):
    p.append(f"completion alert on {days}")
drop = {d: 100 * (1 - cs[d] / cbase) for d in range(1, 31)}
p += [f"day {d} drop {drop[d]:.1f}% is not about {w}%" for d, w in ((10, 4), (11, 8), (12, 12), (13, 22)) if abs(drop[d] - w) > 1]
if man["break_rule"]["metric"] != "checkout_completion_rate":
    p.append("manifest break rule")
print("      completion: baseline %.1f%%, drops on days 10 to 13: %s; lowest %.1f%% on day %d; day 22 %.1f%%, day 23 %.1f%%; alert days %d to %d" % (
    100 * cbase, ", ".join(f"{drop[d]:.1f}%" for d in range(10, 14)), 100 * min(cs.values()), min(cs, key=cs.get), 100 * cs[22], 100 * cs[23], days[0], days[-1]))
check("break rule: completion is the only trigger, on exactly days 13 to 22", p)
low = min(ps, key=ps.get)
print("      payout (effect): baseline $%.2f, day 13 $%.2f (%.1f%%), lowest $%.2f on day %d, day 30 $%.2f" % (pbase, ps[13], 100 * (ps[13] / pbase - 1), ps[low], low, ps[30]))
check("payout clearly falls as an effect", [f"day {d} ${ps[d]:.2f}" for d in range(13, 20) if ps[d] > 0.9 * pbase] + (["no recovery"] if ps[30] < 0.95 * pbase else []))
sq = {"checkout completion": "cc", "seller payout per order": "pp"}
p = [f"{k} day {d}" for k, pre in sq.items() for d in range(1, 31)
     if abs(DB.execute(metrics.resolve(f"{pre}{d}")[0]).fetchone()[0] - series[k][d] * (100 if pre == "cc" else 1)) > 1e-6]
check("SQL agrees with the Excel rows", p)
need = ["visits", "starts", "cc", "ip", "pp", "fr", "refund", "tix", "err", "rating", "speed", "signups"]
check("all spec series exist, plus speed and sign-ups", [f"{m}{d}" for m in need for d in range(3, 31) if not DB.execute(metrics.resolve(f"{m}{d}")[0]).fetchone()[0] and not (m == "signups" and d < 30)])

# ---------------------------------------------------------------- clue isolation
p = []
for c in man["clues"]:
    pats = [re.compile(x, re.I) for x in c["patterns"]]
    home = [i for i in items.values() if i["collection"] == c["collection"] and i["day"] <= 13 and any(x.search(flat[i["id"]]) for x in pats)]
    if not home:
        p.append(f"{c['id']}: piece not found in its own collection by day 13")
    for i in items.values():
        if i["collection"] == c["collection"] or i["day"] > c["until_day"] or i["id"] in c["pattern_exceptions"]:
            continue
        for x in pats:
            m = x.search(flat[i["id"]])
            if m:
                p.append(f"{c['id']} leaks in {i['id']} ({i['collection']}, day {i['day']}): ...{flat[i['id']][max(0, m.start()-40):m.end()+40]}...")
for i in items.values():
    if i["day"] <= 13 and i["owner"] != "Rina Castellan" and re.search(r"\bboard\b", flat[i["id"]], re.I):
        p.append(f"the word board in {i['id']}")
check("clue isolation", p, "every clue found at home, none elsewhere by day 13 (memo: all 30 days)")
p = []
import importlib.util  # noqa: E402
spec_ = importlib.util.spec_from_file_location("people_src", HERE / "source/people.py")
people = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(people)
clue_cols = {c["collection"]: c for c in man["clues"]}
for c in man["clues"]:
    if cols[c["collection"]]["starting_level"] != "private":
        p.append(f"{c['collection']} isn't private")
    pats = [re.compile(y, re.I) for y in c["patterns"]]
    has = lambda i: any(y.search(flat[i["id"]]) for y in pats)  # noqa: E731
    for i in items.values():
        if i["collection"] == c["collection"]:
            mates = [j for j in items.values() if j.get("thread_id") and j.get("thread_id") == i.get("thread_id")]
            if i["day"] > 13:
                p.append(f"{i['id']} is after day 13 but sits in {c['collection']}")
            elif not has(i) and not any(has(j) for j in mates):
                p.append(f"{i['id']} is in {c['collection']} but carries no clue")
        elif i["day"] <= 13 and has(i):
            p.append(f"{i['id']} carries {c['id']} and is {i['level']} in {i['collection']}")
check("every clue item up to day 13 is private, and private clue collections hold only clue items", p)
team13 = [i for i in items.values() if i["level"] == "team" and i["day"] <= 13]
p = [f"{i['id']}: {m[0]}" for i in team13 for y in people.EXPLAINS for m in [re.search(y, flat[i["id"]], re.I)] if m]
news = json.loads((HERE / "news_simulated.json").read_text())["items"]
for nw in news:
    t = json.dumps(nw)
    p += [f"{nw['id']}: {m[0]}" for y in people.EXPLAINS + [z for c in man["clues"] for z in c["patterns"]] for m in [re.search(y, t, re.I)] if m]
owners = {o: sum(1 for i in team13 if i["owner"] == o) for o in {i["owner"] for i in team13}}
p += [f"{o} has only {k} team items by day 13" for o, k in owners.items() if k < 5]
q1 = key["questions"][0]
p += [f"q1 must-cite {x} is already team" for x in q1["must_cite"] if items[x]["level"] == "team"]
check("team items alone can't explain the break on day 13", p, f"{len(team13)} team items searched, {len(people.EXPLAINS)} explanations plus all clue patterns; by owner " + ", ".join(f"{o.split()[0]} {k}" for o, k in sorted(owners.items())))
p = [f"{nw.get('id')} field" for nw in news if nw.get("tag") != "Simulated" or nw.get("company") != "Refoldly" or not nw.get("synthetic") or not nw.get("topics")
     or not set(nw["types"]) <= {"product", "tech", "price", "policy", "deal", "press"} or nw["urgency"] not in (1, 2, 3) or not nw["link"].startswith("https://")
     or ".example/" not in nw["link"] or nw["date"] != f"2026-11-{nw['day']:02d}" or len(nw["outside_lines"]) != 5]
if len(news) != 2:
    p.append("not two items")
check("simulated press", p, ", ".join(f"{x['id']} day {x['day']}" for x in news))
p = [str(f.relative_to(HERE)) for f in HERE.rglob("*") if f.suffix in (".md", ".json", ".txt", ".py", ".sql") and f.name != "validate.py" and "VP Finance" in f.read_text()]
p += [k for k, v in flat.items() if "VP Finance" in v]
peter = next(x for x in man["people"] if x["key"] == "peter")
check("Peter is VP Data and Finance everywhere", p + ([] if peter["title"] == "VP Data and Finance" else [peter["title"]]))
p = []
for c in cols.values():
    if c["marker_word"] and (not c["clue"] or c["id"] == "mkt-rival-memo"):
        hits = {i["collection"] for i in items.values() if c["marker_word"].lower() in flat[i["id"]].lower()}
        if hits != {c["id"]}:
            p.append(f"{c['id']} word {c['marker_word']} in {hits}")
check("private and off marker words stay in their collection", p)

# ---------------------------------------------------------------- nothing about an item's own future
EARLIEST = [(r"rolled back|rollback", 14), (r"\brebates?\b", 16), (r"half pause|paused (for|group)|group b on", 13), (r"fees 2\.0", 30), (r"incident", 7),
            (r"\bretro\b", 19), (r"policy 5", 19), (r"policy 4", 13), (r"black friday", 20), (r"alert (has been |cleared|off)", 22)]
WORD_OK = {("rf-doc-05", "rebates"), ("rf-doc-17", "rebates"), ("rf-mtg-05", "rebates")}  # Finance rows that say no rebate is planned
p, weekday_bad = [], []
WD = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
for i in items.values():
    t, d = flat[i["id"]], i["day"]
    if not 1 <= d <= 30 or i["timestamp"][8:10] != f"{d:02d}":
        p.append(f"{i['id']} date")
    for m in re.finditer(r"\b(?:Nov(?:ember)?\.?)\s+(\d{1,2})\b(?!,? 20(?!26))", t):
        k = int(m[1])
        if k > d and k not in i.get("planned_days", []):
            p.append(f"{i['id']} (day {d}) mentions Nov {k} without it being a listed plan")
    for m in re.finditer(r"\b(?:the|The) (\d{1,2})(?:st|nd|rd|th)\b", t):
        k = int(m[1])
        if k > d and k not in i.get("planned_days", []) and "Oct" not in t[max(0, m.start() - 30):m.end() + 20]:
            p.append(f"{i['id']} (day {d}) mentions the {k}th without it being a listed plan: {t[max(0, m.start()-30):m.end()+20]}")
    for pat, first in EARLIEST:
        m = re.search(pat, t, re.I)
        if m and d < first and (i["id"], m[0].lower()) not in WORD_OK:
            p.append(f"{i['id']} (day {d}) says '{m[0]}' before day {first}: {t[max(0, m.start()-40):m.end()+30]}")
    for m in re.finditer(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+(?:the\s+|Nov(?:ember)?\s+)(\d{1,2})(?:st|nd|rd|th)?\b", t, re.I):
        if dt.date(2026, 11, min(30, int(m[2]))).strftime("%a").lower() != m[1].lower():
            weekday_bad.append(f"{i['id']}: {m[0]}")
    for nrec in i.get("numbers", []):
        if nrec["known_from"] > i["timestamp"][:16]:
            p.append(f"{i['id']} at {i['timestamp'][:16]} quotes {nrec['key']} known from {nrec['known_from']}")
check("no item mentions its own future", p)
check("weekdays match dates", weekday_bad)

# ---------------------------------------------------------------- numbers in text
p, checked = [], 0
for i in items.values():
    for nrec in i.get("numbers", []):
        sql, kind, asof = metrics.resolve(nrec["key"])
        v = metrics.fmt(DB.execute(sql).fetchone()[0], kind, nrec["digits"])
        checked += 1
        if v != nrec["text"] or v not in flat[i["id"]]:
            p.append(f"{i['id']} {nrec['key']}: text {nrec['text']}, database {v}")
check("numbers quoted from the database match it", p, f"{checked} numbers")
p, swept = [], 0
TOK = re.compile(r"\$\d[\d,]*(?:\.\d+)?|\b\d+(?:\.\d+)?%|(?<![\w.,$:/-])\d{1,3}(?:,\d{3})+(?![\w%])|(?<![\w.,$:/#-])\d{3,}(?![\w%:/-])")
for i in items.values():
    t = flat[i["id"]]
    ok = set(man["shared_constants"]) | {x["text"] for x in i.get("numbers", [])} | {x["text"] for x in i.get("assumptions", [])}
    for m in TOK.finditer(t):
        tok = m[0].rstrip(".,")
        swept += 1
        if tok in ok or tok in ("2026", "2024", "2231") or re.search(r"https?://\S*$", t[:m.start()][-120:]):
            continue
        p.append(f"{i['id']}: {tok} in ...{t[max(0, m.start()-35):m.end()+25]}...")
check("every other dollar, percent or large number is declared", p, f"{swept} tokens")

# ---------------------------------------------------------------- answer key and queries
p = []
for q in key["questions"]:
    for x in q["must_cite"] + q["also_fine"]:
        if x not in items:
            p.append(f"{q['id']} {x} doesn't exist")
            continue
        if items[x]["day"] > q["story_day"]:
            p.append(f"{q['id']} {x} is dated after story day {q['story_day']}")
        own = q["room"] == "personal" and items[x]["owner"] == q["member"]
        if items[x]["level"] != "team" and not (own and items[x]["level"] == "private") and items[x]["collection"] not in q["share_first"]:
            p.append(f"{q['id']} {x} isn't visible even after sharing")
    p += [f"{q['id']} share_first {c}" for c in q["share_first"] if c not in cols or cols[c]["starting_level"] != "private" or c == "mkt-rival-memo"]
    if set(q["share_first"]) - {items[x]["collection"] for x in q["must_cite"]}:
        p.append(f"{q['id']} shares more than it needs")
    if not q["must_cite"]:
        p.append(f"{q['id']} has nothing to cite")
    for k in q["metric_keys"]:
        if metrics.resolve(k)[2].day > q["story_day"] + 1 and metrics.resolve(k)[2].month == 11:
            p.append(f"{q['id']} metric {k} is later than its day")
check("answer key ids exist and are visible once share_first is shared", p, "15 questions")
p, info = [], []
for f in sorted((HERE / "queries").glob("*.sql")):
    try:
        r = DB.execute(f.read_text()).fetchall()
        info.append(str(len(r)))
        if not r or "-- Question:" not in f.read_text():
            p.append(f"{f.name}: no rows or no question")
    except sqlite3.Error as ex:
        p.append(f"{f.name}: {ex}")
check("all SQL queries run and return rows", p, "rows: " + ", ".join(info))
p = [k for k, v in text.items() if re.search(r"sk-[A-Za-z0-9]{10,}|api[_-]?key|\b\d{3}-\d{2}-\d{4}\b", v, re.I)]
check("no keys or personal numbers", p)
print(f"\n{len(passes)} checks passed, {len(fails)} failed" + (": " + ", ".join(fails) if fails else ""))
sys.exit(1 if fails else 0)
