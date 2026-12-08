"""The four document workbooks: finance model, GTM tracker, spec sheet with test plan, seller survey. Synthetic."""
import datetime as dt
import random

import xlsxwriter


def book(path, title, author, when, syn):
    wb = xlsxwriter.Workbook(path)
    wb.set_properties({"title": title, "author": author, "comments": syn, "created": when})
    F = {"h": wb.add_format({"bold": True, "bg_color": "#E7EEF4", "border": 1, "text_wrap": True, "valign": "top"}),
         "t": wb.add_format({"bold": True, "font_size": 14}), "w": wb.add_format({"text_wrap": True, "valign": "top"}),
         "usd": wb.add_format({"num_format": "$#,##0.00"}), "usd0": wb.add_format({"num_format": "$#,##0"}),
         "pct": wb.add_format({"num_format": "0.0%"}), "n": wb.add_format({"num_format": "#,##0"}),
         "in": wb.add_format({"num_format": "#,##0.00", "font_color": "#1F4E9E"}), "g": wb.add_format({"italic": True, "font_color": "#808080"}),
         "d": wb.add_format({"num_format": "mmm d", "align": "left"}), "b": wb.add_format({"bold": True})}
    return wb, F


def sheet(wb, name, syn, widths):
    ws = wb.add_worksheet(name)
    ws.set_header("&C" + syn)
    ws.set_footer("&C" + syn)
    for i, w in enumerate(widths):
        ws.set_column(i, i, w)
    return ws


def finance_model(folder, Render, add_item, iso, syn):
    r = Render()
    wb, F = book(folder / "Fee_Model.xlsx", "Fee model", "Lucia Prieto", dt.datetime(2026, 11, 6, 8), syn)
    a = sheet(wb, "Assumptions", syn, [4, 34, 14, 60])
    a.write("A1", "Fee model v1.0: assumptions", F["t"])
    a.write("A2", "Owner Peter Lindqvist. Built by Lucia Prieto. November 6, 2026. " + syn, F["g"])
    for c, v in enumerate(["#", "Input", "Value", "Source and note"]):
        a.write(2, c, v, F["h"])
    rows = [("Orders per day", 490, "n", "October close, tied to ledger"), ("Average item price", 38.40, "usd", "October close, tied to ledger"),
            ("Conversion change, every month", 0, "pct", "Held flat. No evidence either way"),
            ("Item price change, every month", 0, "pct", "Held flat. No evidence either way"),
            ("Refund rate", 0.031, "pct", "October. Was rounded to 3% in the Nov 5 draft"), ("Classic seller fee", 0.15, "pct", "Current policy"),
            ("Split seller fee", 0.10, "pct", "PRD v1.3"), ("Split buyer fee, percent", 0.05, "pct", "PRD v1.3"),
            ("Split buyer fee, flat", 1.50, "usd", "PRD v1.3"), ("Days per month", 30, "n", "Fixed"),
            ("Rebates and discounts", 0, "usd", "None planned")]
    for i, (n, v, f, s) in enumerate(rows):
        a.write(3 + i, 0, i + 1); a.write(3 + i, 1, n); a.write(3 + i, 2, v, F[f]); a.write(3 + i, 3, s, F["w"])
    e = sheet(wb, "Per order", syn, [34, 14, 14, 14])
    for c, v in enumerate(["Per order, dollars", "Classic", "Split Fees", "Change"]):
        e.write(0, c, v, F["h"])
    lines = [("Seller fee", "=Assumptions!C5*Assumptions!C9", 5.76, "=Assumptions!C5*Assumptions!C10", 3.84),
             ("Buyer fee, percent part", "=0", 0, "=Assumptions!C5*Assumptions!C11", 1.92),
             ("Buyer fee, flat part", "=0", 0, "=Assumptions!C12", 1.5)]
    for i, (n, f1, v1, f2, v2) in enumerate(lines, 1):
        e.write(i, 0, n); e.write_formula(i, 1, f1, F["usd"], v1); e.write_formula(i, 2, f2, F["usd"], v2)
        e.write_formula(i, 3, f"=C{i+1}-B{i+1}", F["usd"], round(v2 - v1, 2))
    e.write(4, 0, "Revenue to us", F["b"]); e.write_formula(4, 1, "=SUM(B2:B4)", F["usd"], 5.76); e.write_formula(4, 2, "=SUM(C2:C4)", F["usd"], 7.26)
    e.write_formula(4, 3, "=C5-B5", F["usd"], 1.5)
    e.write(5, 0, "Seller keeps"); e.write_formula(5, 1, "=Assumptions!C5-B2", F["usd"], 32.64); e.write_formula(5, 2, "=Assumptions!C5-C2", F["usd"], 34.56)
    e.write_formula(5, 3, "=C6-B6", F["usd"], 1.92)
    e.write(6, 0, "Buyer pays, before shipping"); e.write_formula(6, 1, "=Assumptions!C5", F["usd"], 38.4)
    e.write_formula(6, 2, "=Assumptions!C5+C3+C4", F["usd"], 41.82); e.write_formula(6, 3, "=C7-B7", F["usd"], 3.42)
    e.write(8, 0, "The percent changes cancel. All of the lift is the flat part.", F["g"])
    m = sheet(wb, "Monthly", syn, [30] + [11] * 12)
    m.write(0, 0, "Month after launch", F["h"])
    labels = ["Orders", "Conversion change", "Revenue, Classic", "Revenue, Split Fees", "Lift before refunds", "Refund give-back", "Rebates", "Lift after refunds"]
    for i, l in enumerate(labels, 1):
        m.write(i, 0, l, F["b"] if i == 8 else None)
    for k in range(12):
        c = k + 1
        L = chr(ord("B") + k)
        m.write(0, c, f"M{k+1}", F["h"])
        m.write_formula(1, c, f"=Assumptions!$C$4*Assumptions!$C$13*(1+{L}3)", F["n"], 14700)
        m.write_formula(2, c, "=Assumptions!$C$6", F["pct"], 0)
        m.write_formula(3, c, f"={L}2*'Per order'!$B$5", F["usd0"], 84672)
        m.write_formula(4, c, f"={L}2*'Per order'!$C$5", F["usd0"], 106722)
        m.write_formula(5, c, f"={L}5-{L}4", F["usd0"], 22050)
        m.write_formula(6, c, f"=-{L}2*Assumptions!$C$8*('Per order'!$C$5-'Per order'!$B$5)", F["usd0"], -683.55)
        m.write_formula(7, c, "=-Assumptions!$C$14", F["usd0"], 0)
        m.write_formula(8, c, f"=SUM({L}6:{L}8)", F["usd0"], 21366.45)
    v = sheet(wb, "Version log", syn, [10, 12, 16, 60])
    for c, x in enumerate(["Version", "Date", "Who", "What"]):
        v.write(0, c, x, F["h"])
    for i, row in enumerate([("0.1", "Nov 3", "Lucia", "v0.8 rates, dropped"), ("0.9", "Nov 5", "Lucia", "v1.3 rates. Refund rate rounded"),
                             ("1.0", "Nov 6", "Lucia, Peter", "Refund rate un-rounded. Refund give-back on its own row. No break-even tab")], 1):
        for c, x in enumerate(row):
            v.write(i, c, x, F["w"])
    wb.close()
    for t, why in [("$5.76", "model"), ("$7.26", "model"), ("490", "October average"), ("3%", "rounded refund rate in the Nov 5 draft")]:
        r(f"[[{t}::{why}]]")
    add_item("rf-doc-17", "document", "documents/Fee_Model.xlsx", "Fee model v1.0 (workbook)", "lucia", "fin-fee-model", iso(6, "08:00"),
             "finance_model, fees, revenue, conversion", r, "failed@16")


def gtm_tracker(folder, Render, add_item, iso, syn):
    r = Render()
    wb, F = book(folder / "GTM_Tracker.xlsx", "GTM tracker", "Camille Dufresne", dt.datetime(2026, 11, 9, 13), syn)
    ws = sheet(wb, "Tasks", syn, [5, 44, 12, 10, 14, 50])
    for c, x in enumerate(["#", "Task", "Owner", "Due", "Status", "Notes"]):
        ws.write(0, c, x, F["h"])
    T = [("Headline approved", "Dalia", 6, "Done", "Keep More of every sale. Rina ok"), ("Seller email draft", "Camille", 5, "Done", ""),
         ("Seller email review, Support", "Marisol", 6, "Done", "Page of notes. Took most of them"), ("Seller email review, Legal", "Dalia", 6, "Done", "By email"),
         ("In-app card, seller", "Camille", 8, "Done", ""), ("Paid social creative, 11 sizes", "Camille", 6, "Done", "Green one for the push"),
         ("Paid social audiences", "Camille", 9, "Done", "Seller lookalikes. Some buyers will see it"), ("Push, build", "Camille", 9, "Done", "Both sizes"),
         ("Push, segments", "Dalia", 9, "Not doing", "All users. Camille asked twice, see notes"), ("FAQ draft", "Camille", 6, "Done", ""),
         ("FAQ final", "Camille", 9, "Done", "FAQ 3 follows PRD R4"), ("Support macros match FAQ", "Marisol", 9, "Done", "Three macros"),
         ("Rates in all copy match PRD v1.3", "Dalia", 9, "In progress", "Buyer fee 4% + $1.00"), ("Receipt wording", "Jonah", 9, "Done", "Legal ok"),
         ("Columbus meetup", "Gus", 7, "Done", "41 came. No fee talk"), ("Top seller calls", "Gus", 9, "Done", "Top tier list from Lucia"),
         ("Renata quote", "Gus", 20, "Waiting", "Ask after she's seen it work"), ("See buyer fee line on a phone", "Camille", 9, "Open", "Asked Jonah on the 6th"),
         ("Help center article", "Marisol", 9, "Done", ""), ("Social reply guide", "Camille", 10, "In progress", ""), ("App store text", "Noor", 10, "Done", "Says bug fixes. Fine"),
         ("Push send", "Camille", 13, "Scheduled", "Noon, all users"), ("First-week read-out", "Camille", 17, "Planned", ""), ("Wrap-up", "Dalia", 30, "Planned", "")]
    for i, (t, o, d, s, n) in enumerate(T, 1):
        ws.write(i, 0, i); ws.write(i, 1, t, F["w"]); ws.write(i, 2, o); ws.write_datetime(i, 3, dt.datetime(2026, 11, d), F["d"]); ws.write(i, 4, s); ws.write(i, 5, n, F["w"])
    ws.write(len(T) + 2, 1, "Owner Dalia Okafor. Last edit November 9, 2026. " + syn, F["g"])
    ws.freeze_panes(1, 0)
    b = sheet(wb, "Budget", syn, [26, 14, 14, 14, 36])
    for c, x in enumerate(["Line", "Planned", "Committed", "Left", "Note"]):
        b.write(0, c, x, F["h"])
    for i, (l, p, k, n) in enumerate([("Paid social", 12500, 5200, "First ten days"), ("Creative", 2800, 2800, "Spent"),
                                      ("Seller events", 1700, 950, "Columbus 600, Strip District table 350"), ("Held back", 1000, 0, "")], 1):
        b.write(i, 0, l); b.write(i, 1, p, F["usd0"]); b.write(i, 2, k, F["usd0"]); b.write_formula(i, 3, f"=B{i+1}-C{i+1}", F["usd0"], p - k); b.write(i, 4, n)
    b.write(5, 0, "Total", F["b"])
    for c, v in ((1, 18000), (2, 8950), (3, 9050)):
        b.write_formula(5, c, f"=SUM({'ABCD'[c]}2:{'ABCD'[c]}5)", F["usd0"], v)
    g = sheet(wb, "Goals", syn, [40, 16, 16, 44])
    for c, x in enumerate(["Goal", "Target", "Baseline", "How we'll read it"]):
        g.write(0, c, x, F["h"])
    for i, row in enumerate([("New sellers, first week", "60", "Not pulled", "Sign-ups with is_seller"), ("New listings a day", "Visible lift", "Not pulled", "listings by listed_at"),
                             ("Push reply tone", "Mostly kind", "n/a", "Camille reads the first hour"), ("Buyer reaction", "No target", "n/a", "Not planned for")], 1):
        for c, x in enumerate(row):
            g.write(i, c, x, F["w"])
    wb.close()
    for t, why in [("4%", "v0.8 draft fee, superseded by v1.3, still in row 14"), ("$1.00", "v0.8 draft fee, superseded by v1.3, still in row 14"), ("600", "event budget"), ("350", "event budget")]:
        r(f"[[{t}::{why}]]")
    add_item("rf-doc-18", "document", "documents/GTM_Tracker.xlsx", "GTM tracker (workbook)", "camille", "mkt-campaign", iso(9, "13:00"),
             "campaign, launch, fees, versions", r, planned="10,13,17,20,30")


def spec_and_tests(folder, Render, add_item, iso, syn):
    r = Render()
    wb, F = book(folder / "Split_Fees_Spec_Sheet_and_Test_Plan.xlsx", "Split Fees spec sheet and test plan", "Noor Haddad", dt.datetime(2026, 11, 7, 16), syn)
    s = sheet(wb, "Fee rules", syn, [30, 18, 18, 50])
    for c, x in enumerate(["Rule", "Classic", "Split Fees", "Note"]):
        s.write(0, c, x, F["h"])
    for i, row in enumerate([("Policy id", "1", "2", "Groups A and B both map to 2 at launch"), ("Seller fee", "15% of item", "10% of item", "Shipping excluded"),
                             ("Buyer fee", "None", "5% of item plus $1.50", "Shipping excluded"), ("Rounding", "Half up, cent", "Half up, cent, after the flat part", "Server only"),
                             ("Quote life", "n/a", "30 minutes", "Live quote wins over a policy change"), ("Full refund", "Item price", "Item price plus whole buyer fee", "PRD R7"),
                             ("Part refund", "Item share", "Item share, buyer fee kept", "Not in PRD. Support decides"), ("Minimum item", "$5", "$5", "Listing rule"),
                             ("Currency", "USD", "USD", "")], 1):
        for c, x in enumerate(row):
            s.write(i, c, x, F["w"])
    s.write(11, 0, "Owner Ishan Veras. Version 1.1, November 7, 2026. " + syn, F["g"])
    e = sheet(wb, "Worked examples", syn, [14] * 7)
    for c, x in enumerate(["Item price", "Seller fee, Classic", "Seller nets, Classic", "Seller fee, Split", "Seller nets, Split", "Buyer fee, Split", "Buyer pays, Split"]):
        e.write(0, c, x, F["h"])
    from decimal import Decimal, ROUND_HALF_UP
    q = lambda x: float(Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP))
    for i, p in enumerate([5, 8, 12, 15, 18, 19.99, 24.5, 38.4, 40, 60, 79.95, 120, 250], 1):
        k = i + 1
        D = Decimal(str(p))
        sc, ss_, bf = q(D * Decimal("0.15")), q(D * Decimal("0.10")), q(D * Decimal("0.05") + Decimal("1.5"))
        e.write(i, 0, p, F["usd"])
        for c, (f, v) in enumerate([(f"=ROUND(A{k}*0.15,2)", sc), (f"=A{k}-B{k}", q(p - sc)), (f"=ROUND(A{k}*0.1,2)", ss_), (f"=A{k}-D{k}", q(p - ss_)),
                                    (f"=ROUND(A{k}*0.05+1.5,2)", bf), (f"=A{k}+F{k}", q(p + bf))], 1):
            e.write_formula(i, c, f, F["usd"], v)
    m = sheet(wb, "App matrix", syn, [14, 26, 26, 24, 40])
    for c, x in enumerate(["App", "Checkout flow", "Asks for quote when", "First screen with fee", "Note"]):
        m.write(0, c, x, F["h"])
    for i, row in enumerate([("4.0", "Old cart", "Cart opens", "Cart", "About 5% of visits"), ("4.1", "Old cart", "Cart opens", "Cart", "Most users on Nov 7"),
                             ("4.2", "New checkout", "Payment sheet opens", "Payment sheet", "Known gap, RFD-2231, deferred to 4.3")], 1):
        for c, x in enumerate(row):
            m.write(i, c, x, F["w"])
    t = sheet(wb, "Test plan", syn, [8, 50, 12, 12, 12, 44])
    for c, x in enumerate(["Id", "Case", "Priority", "Platform", "Result", "Notes"]):
        t.write(0, c, x, F["h"])
    cases = [("Seller fee 10% on a $40 item", "P0", "Both", "Pass", ""), ("Buyer fee on a $40 item is $3.50", "P0", "Both", "Pass", ""), ("Buyer fee on $19.99 rounds to $2.50", "P0", "Both", "Pass", "2.4995, half up"),
             ("Minimum item $5", "P0", "Both", "Pass", "Fee $1.75"), ("Shipping not in the fee base", "P0", "Both", "Pass", ""), ("Receipt shows buyer fee line", "P0", "Both", "Pass", ""),
             ("Payout screen shows 10%", "P0", "Both", "Pass", "Refresh needed on Android"), ("Full refund returns the flat part", "P0", "Both", "Pass", ""),
             ("Part refund", "P1", "Both", "Blocked", "No rule in PRD"), ("Quote expires at 30 minutes", "P0", "Both", "Pass", ""), ("Policy change during a live quote", "P0", "Both", "Pass", "Clock override"),
             ("Two quotes for one cart", "P1", "Both", "Pass", "Second voids first"), ("Offer accepted after quote", "P0", "Both", "Pass", ""), ("Fee service slow", "P0", "Both", "Pass", "Pay button off"),
             ("Fee service down", "P0", "Both", "Pass", "Pay button off"), ("Retry after timeout", "P1", "iOS", "Pass", ""), ("Retry after timeout", "P1", "Android", "Fail", "Spinner sticks. Fixed, retest passed Nov 7"),
             ("Dark mode contrast", "P2", "Both", "Pass", ""), ("Screen reader order", "P1", "iOS", "Pass", ""), ("Screen reader order", "P1", "Android", "Not run", "No device this week"),
             ("Fee on item page", "P1", "Both", "Not run", "Not in 4.2"), ("Fee on cart, 4.1", "P0", "Both", "Pass", ""), ("Fee before payment sheet, 4.2", "P1", "Both", "Fail", "RFD-2231. Accepted by Ishan Nov 6"),
             ("Group B mapped to a different policy", "P1", "Server", "Pass", "R8"), ("Switch back by policy id", "P0", "Server", "Pass", "Under two minutes"), ("Old payments library still works", "P0", "Both", "Pass", ""),
             ("Holiday load", "P1", "Server", "Not run", "Bashir, next week"), ("Seller in two roles buys from self", "P2", "Both", "Pass", "Blocked as it should be")]
    for i, row in enumerate(cases, 1):
        t.write(i, 0, f"TC{i:02d}")
        for c, x in enumerate(row, 1):
            t.write(i, c, x, F["w"])
    t.freeze_panes(1, 0)
    wb.close()
    for x in ("$40", "$3.50", "$2.50", "$1.75", "$19.99", "$5"):
        r(f"[[{x}::worked example]]")
    add_item("rf-doc-19", "document", "documents/Split_Fees_Spec_Sheet_and_Test_Plan.xlsx", "Split Fees spec sheet and test plan (workbook)", "noor", "tech-release-gap",
             iso(7, "16:00"), "fees, checkout, fee_display, app_release, testing", r)


SURVEY_TEXT = ["I price it at what the last one went for minus a dollar so mine goes first", "whatever it says under sold items, I don't do math", "honestly I forget there's a fee until the payout",
               "I look at three that sold and go in the middle", "my daughter tells me", "I start high and wait a week", "what I paid, divided by three, roughly", "depends if I need the closet space",
               "I check what it sold for last month, coats are different in fall", "I used to count the fee, now I just want it gone", "sold listings. always sold listings",
               "I know what my denim is worth and so do the people who buy it", "the fee's the fee. shipping is what gets me", "same as the one next to it"]


def seller_survey(folder, Render, add_item, iso, syn):
    r = Render()
    rng = random.Random(7)
    wb, F = book(folder / "Seller_Survey_Oct_2026.xlsx", "Seller survey, October 2026", "Marisol Quan", dt.datetime(2026, 11, 3, 10), syn)
    q6 = ["similar items that sold"] * 151 + ["gut feel"] * 25 + ["what's left after fees"] * 19 + ["something else"] * 17
    q2 = ["yes"] * 161 + ["no"] * 18 + ["not sure"] * 33
    q4 = ["shipping cost"] * 74 + ["time to sell"] * 61 + ["selling fee"] * 48 + ["photos"] * 29
    for x in (q6, q2, q4):
        rng.shuffle(x)
    s = sheet(wb, "Summary", syn, [62, 28, 10, 10])
    s.write("A1", "Seller survey, October 2026", F["t"])
    s.write("A2", "212 responses, fielded Oct 19 to 30, in-app. Owner Theo Marlowe, run by Marisol Quan. " + syn, F["g"])
    for c, x in enumerate(["Question", "Answer", "Count", "Share"]):
        s.write(3, c, x, F["h"])
    row = 4
    for q, col, vals in [("Q2. Would you be open to a lower selling fee?", "D", q2), ("Q4. What's the hardest part of selling here?", "E", q4),
                         ("Q6. When you set a price for an item, what do you mostly go by?", "F", q6)]:
        for a in sorted(set(vals), key=lambda z: -vals.count(z)):
            n = vals.count(a)
            s.write(row, 0, q, F["w"]); s.write(row, 1, a)
            s.write_formula(row, 2, f'=COUNTIF(Responses!{col}2:{col}213,B{row+1})', F["n"], n)
            s.write_formula(row, 3, f"=C{row+1}/212", F["pct"], n / 212)
            row += 1
    s.write(row + 1, 0, "Q2 is a leading question. Don't quote it without the wording. MQ", F["g"])
    s.write(row + 2, 0, "We didn't ask what people would do if the fee changed.", F["g"])
    w = sheet(wb, "Responses", syn, [8, 10, 14, 12, 18, 26, 70])
    for c, x in enumerate(["resp", "tier", "months_selling", "q2", "q4", "q6", "q6_comment"]):
        w.write(0, c, x, F["h"])
    texts = {}
    for k, i in enumerate(rng.sample([j for j in range(212) if q6[j] == "similar items that sold"], 9)):
        texts[i] = [SURVEY_TEXT[j] for j in (0, 1, 3, 8, 10, 13, 11, 12, 2)][k]
    for k, i in enumerate(rng.sample([j for j in range(212) if q6[j] != "similar items that sold"], 5)):
        texts[i] = [SURVEY_TEXT[j] for j in (4, 5, 6, 7, 9)][k]
    for i in range(212):
        w.write(i + 1, 0, i + 1); w.write(i + 1, 1, rng.choices(["casual", "regular", "top"], [60, 30, 10])[0]); w.write(i + 1, 2, rng.randint(1, 38))
        w.write(i + 1, 3, q2[i]); w.write(i + 1, 4, q4[i]); w.write(i + 1, 5, q6[i])
        if i in texts:
            w.write(i + 1, 6, texts[i])
    w.freeze_panes(1, 0)
    wb.close()
    r("[[212::seller survey sample size]]")
    add_item("rf-doc-20", "document", "documents/Seller_Survey_Oct_2026.xlsx", "Seller survey, October 2026 (workbook)", "marisol", "prod-research",
             iso(3, "10:00"), "research, seller_pricing, seller_community", r, "ignored@14")


def build_all(folder, Render, add_item, iso, syn):
    finance_model(folder, Render, add_item, iso, syn)
    gtm_tracker(folder, Render, add_item, iso, syn)
    spec_and_tests(folder, Render, add_item, iso, syn)
    seller_survey(folder, Render, add_item, iso, syn)
