"""Render the text items, documents, manifest and answer key from source/ and the database. Synthetic data.

Run after build_database.py:  python build_content.py
Markup in source files:  {{key|digits}} is a number from the database (see metrics.py).
                         [[text::reason]] is a stated assumption or outside figure, not from the database.
"""
import datetime as dt
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "source"))
import load_sqlite  # noqa: E402
import metrics  # noqa: E402
from people import CLUES, COLLECTIONS, CONST, PEOPLE, PERSONAS, email  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="refoldly_"))
DB = sqlite3.connect(load_sqlite.load(TMP / "rf.sqlite"))
SYN = "Synthetic. Refoldly is a fictional company."
items = []


def iso(d, hm):
    h, m = map(int, hm.split(":"))
    return f"2026-11-{int(d):02d}T{h:02d}:{m:02d}:00-05:00"  # New York is UTC-5 from 2 am on Nov 1


class Render:
    def __init__(self):
        self.numbers, self.assumptions, self.planned = [], [], set()

    def __call__(self, text):
        def db(m):
            key, _, opt = m[1].partition("|")
            sql, kind, asof = metrics.resolve(key)
            out = metrics.fmt(DB.execute(sql).fetchone()[0], kind, opt)
            rec = {"key": key, "text": out, "digits": opt or None, "known_from": asof.isoformat(timespec="minutes")}
            if rec not in self.numbers:
                self.numbers.append(rec)
            return out

        def fixed(m):
            rec = {"text": m[1], "reason": m[2]}
            if rec not in self.assumptions:
                self.assumptions.append(rec)
            return m[1]

        def plan(m):
            self.planned.add(int(m[1]))
            return ""
        text = re.sub(r"\s*@plan:(\d+)", plan, text)
        text = re.sub(r"\[\[(.+?)::(.+?)\]\]", fixed, text)
        return re.sub(r"\{\{(.+?)\}\}", db, text)


def blocks(path):
    raw = (HERE / "source" / path).read_text(encoding="utf-8")
    for part in re.split(r"^=== ", raw, flags=re.M)[1:]:
        head, body = part.split("\n---\n", 1) if "\n---\n" in part else part.split("\n", 1)
        yield head, body.strip("\n")


def header(head):
    lines = head.split("\n")
    d = {"n": lines[0].strip(), "meta": []}
    for ln in lines[1:]:
        k, _, v = ln.partition(":")
        if k == "meta":
            a, _, b = v.partition("|")
            d["meta"].append((a.strip(), b.strip()))
        elif k:
            d[k.strip()] = v.strip()
    return d


def add_item(iid, typ, file, title, author, col, ts, topics, r, outcome=None, planned="", **extra):
    owner = COLLECTIONS[col][0]
    it = {"id": iid, "type": typ, "file": file, "title": title, "author": PEOPLE[author][0],
          "owner": PEOPLE[owner][0], "collection": col, "level": COLLECTIONS[col][2],
          "day": int(ts[8:10]), "timestamp": ts, "topics": [t.strip() for t in topics.split(",") if t.strip()]}
    if outcome:
        o, _, d = outcome.partition("@")
        it["outcome"], it["outcome_day"] = o, int(d)
    plan = {int(x) for x in planned.replace(" ", "").split(",") if x} | r.planned
    if plan:
        it["planned_days"] = sorted(plan)
    if r.numbers:
        it["numbers"] = r.numbers
    if r.assumptions:
        it["assumptions"] = r.assumptions
    it.update(extra)
    it["synthetic"] = True
    items.append(it)
    return it


# ------------------------------------------------------------------ emails
def build_emails():
    out, subj_thread = [], {}
    for f in ("emails_a.txt", "emails_b.txt"):
        for head, body in blocks(f):
            h, r = header(head), Render()
            iid = f"rf-email-{int(h['n']):03d}"
            d, hm = h["date"].split()
            subject, text = r(h["subject"]), r(body)
            base = re.sub(r"^(Re|FW): ", "", subject)
            thread = subj_thread.setdefault(base, f"rf-mail-thread-{int(h['n']):03d}")
            names = lambda s: [email(x.strip()) for x in s.split(",") if x.strip()]
            it = add_item(iid, "email", "emails.json", subject, h["from"], h["col"], iso(d, hm), h["topics"], r,
                          h.get("outcome"), h.get("planned", ""))
            out.append({"id": iid, "from": email(h["from"]), "to": names(h["to"]), "cc": names(h.get("cc", "")),
                        "subject": subject, "timestamp": iso(d, hm), "body": text, "thread_id": thread,
                        "owner": it["owner"], "collection": h["col"], "level": it["level"], "day": it["day"], "synthetic": True})
    out.sort(key=lambda e: e["timestamp"])
    (HERE / "emails.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ slack
def build_slack():
    rows = []
    raw = (HERE / "source/slack.txt").read_text(encoding="utf-8")
    for part in re.split(r"^=== ", raw, flags=re.M)[1:]:
        lines = part.strip().split("\n")
        tid, channel, col, topics = [x.strip() for x in lines[0].split(" | ")]
        for ln in lines[1:]:
            m = re.match(r"(\w+) (\d+) (\d+:\d+) \| (.*)", ln)
            rows.append((iso(m[2], m[3]), tid, channel, col, topics, m[1], m[4]))
    rows.sort(key=lambda x: (x[0], x[1]))
    out = []
    for k, (ts, tid, channel, col, topics, who, text) in enumerate(rows, 1):
        r, iid = Render(), f"rf-slack-{k:03d}"
        body = r(text)
        it = add_item(iid, "slack_message", "slack_messages.json", f"#{channel}", who, col, ts, topics, r,
                      thread_id=f"rf-thread-{tid[1:]}", channel=channel)
        out.append({"id": iid, "channel": channel, "author": PEOPLE[who][0], "timestamp": ts, "text": body,
                    "thread_id": f"rf-thread-{tid[1:]}", "owner": it["owner"], "collection": col, "level": it["level"],
                    "day": it["day"], "synthetic": True})
    (HERE / "slack_messages.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ meetings
def build_meetings():
    folder = HERE / "meetings"
    for old in folder.glob("*.txt"):
        old.unlink()
    for f in ("meetings_a.txt", "meetings_b.txt", "meetings_c.txt"):
        raw = (HERE / "source" / f).read_text(encoding="utf-8")
        for part in re.split(r"^=== ", raw, flags=re.M)[1:]:
            lines = part.strip("\n").split("\n")
            cut = next(i for i, l in enumerate(lines) if re.match(r"[A-Z][a-z]+: ", l))
            h, r = header("\n".join(lines[:cut])), Render()
            body = r("\n".join(lines[cut:]))
            d, start, end = h["date"].split()
            iid, who = f"rf-mtg-{int(h['n']):02d}", [w.strip() for w in h["who"].split(",")]
            slug = re.sub(r"[^a-z0-9]+", "-", h["title"].lower()).strip("-")
            name = f"2026-11-{int(d):02d}_{slug}.txt"
            owner = PEOPLE[COLLECTIONS[h["col"]][0]][0]
            wd = dt.date(2026, 11, int(d)).strftime("%A")
            att = ", ".join(f"{PEOPLE[w][0]} ({PEOPLE[w][1].split(' (')[0]})" for w in who)
            top = (f"Meeting: {h['title']}\nDate: {wd}, November {int(d)}, 2026\nTime: {start} to {end} Eastern\nAttendees: {att}\n"
                   f"Recording owner: {owner}\nItem: {iid}\nNotice: {SYN} Auto transcript, lightly cleaned.\n\n")
            (folder / name).write_text(top + body + "\n", encoding="utf-8")
            add_item(iid, "meeting", f"meetings/{name}", h["title"], COLLECTIONS[h["col"]][0], h["col"], iso(d, end), h["topics"], r,
                     h.get("outcome"), h.get("planned", ""), attendees=[PEOPLE[w][0] for w in who])


# ------------------------------------------------------------------ documents
def parse_md(text):
    """-> list of (kind, payload): h1, h2, p, ul, ol, table"""
    out, tab = [], []
    for ln in text.split("\n") + [""]:
        if ln.startswith("|"):
            tab.append([c.strip() for c in ln.strip().strip("|").split("|")])
            continue
        if tab:
            w = max(len(x) for x in tab)
            out.append(("table", [x + [""] * (w - len(x)) for x in tab]))
            tab = []
        if ln.startswith("## "):
            out.append(("h2", ln[3:]))
        elif ln.startswith("# "):
            out.append(("h1", ln[2:]))
        elif ln.startswith("- "):
            out.append(("ul", ln[2:]))
        elif re.match(r"\d+\. ", ln):
            out.append(("ol", ln))
        elif ln.strip():
            out.append(("p", ln))
    return out


def meta_rows(h):
    d = int(h["date"].split()[0])
    rows = [("Author", f"{PEOPLE[h['author']][0]}, {PEOPLE[h['author']][1]}"), ("Owner", f"{PEOPLE[h['owner']][0]}, {PEOPLE[h['owner']][1]}"),
            ("Date", f"November {d}, 2026")]
    return rows + h["meta"]


def col_widths(rows, total):
    """Share the width by text length, but never narrower than the longest word."""
    n = len(rows[0])
    longest = [max(len(w) for r in rows for w in (r[j].split() or [""])) for j in range(n)]
    floor = [total * max(0.06, (x * 0.085 + 0.2) / 6.5) for x in longest]
    want = [min(60, max(8, max(len(r[j]) for r in rows))) for j in range(n)]
    spare = max(0, total - sum(floor))
    out = [a + spare * b / sum(want) for a, b in zip(floor, want)]
    return [x * total / sum(out) for x in out]


def write_docx(path, h, blks):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor, Inches
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    for s in doc.sections:
        s.left_margin = s.right_margin = Inches(1)
        s.top_margin = s.bottom_margin = Inches(0.9)
        for p in (s.header.paragraphs[0], s.footer.paragraphs[0]):
            p.text = SYN
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.runs[0].font.size = Pt(8)
            p.runs[0].font.color.rgb = RGBColor(0x80, 0x80, 0x80)
    t = doc.add_heading(h["title"], 0)
    for run in t.runs:
        run.font.size = Pt(20)

    def shade(cell):
        x = OxmlElement("w:shd")
        x.set(qn("w:val"), "clear"); x.set(qn("w:fill"), "E7EEF4")
        cell._tc.get_or_add_tcPr().append(x)

    def table(rows, head=True, widths=None):
        tb = doc.add_table(rows=len(rows), cols=len(rows[0]))
        tb.style = "Table Grid"
        tb.autofit = False
        widths = widths or col_widths(rows, 6.5)
        for j, w in enumerate(widths):
            tb.columns[j].width = Inches(w)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                c = tb.cell(i, j)
                c.text = v
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(1)
                    for run in p.runs:
                        run.font.size = Pt(9.5)
                        run.bold = (head and i == 0) or (not head and j == 0)
                if (head and i == 0) or (not head and j == 0):
                    shade(c)
                c.width = Inches(widths[j])
        doc.add_paragraph().paragraph_format.space_after = Pt(2)
    table(meta_rows(h), head=False, widths=[1.5, 5.0])
    for kind, v in blks:
        if kind == "h1":
            doc.add_heading(v, 1)
        elif kind == "h2":
            doc.add_heading(v, 2)
        elif kind == "ul":
            doc.add_paragraph(v, style="List Bullet")
        elif kind == "ol":
            doc.add_paragraph(v).paragraph_format.left_indent = Inches(0.2)
        elif kind == "table":
            table(v)
        else:
            doc.add_paragraph(v)
    cp = doc.core_properties
    cp.author, cp.title, cp.comments = PEOPLE[h["author"]][0], h["title"], SYN
    d, hm = h["date"].split()
    hh, mm = map(int, hm.split(":"))
    cp.created = cp.modified = dt.datetime(2026, 11, int(d), hh, mm)
    cp.last_modified_by = PEOPLE[h["author"]][0]
    doc.save(path)


def write_pdf(path, h, blks):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.8, leading=13.5, spaceAfter=5)
    cell = ParagraphStyle("c", parent=body, fontSize=8.8, leading=11, spaceAfter=0)
    chead = ParagraphStyle("ch", parent=cell, fontName="Helvetica-Bold")
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=13.5, spaceBefore=10, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, spaceBefore=6, spaceAfter=3)
    title = ParagraphStyle("t", parent=ss["Title"], fontSize=18, alignment=0, spaceAfter=8)
    bullet = ParagraphStyle("bl", parent=body, leftIndent=14, bulletIndent=3)
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    W = 6.7 * inch

    def table(rows, head=True, widths=None):
        data = [[Paragraph(esc(v), chead if (head and i == 0) or (not head and j == 0) else cell) for j, v in enumerate(r)]
                for i, r in enumerate(rows)]

        if not widths:
            widths = col_widths(rows, W)
        t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
        shade = ("BACKGROUND", (0, 0), (-1, 0) if head else (0, -1), colors.HexColor("#E7EEF4"))
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), shade, ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t
    flow = [Paragraph(esc(h["title"]), title), table(meta_rows(h), head=False, widths=[1.3 * inch, 5.4 * inch]), Spacer(1, 8)]
    for kind, v in blks:
        if kind == "table":
            flow += [table(v), Spacer(1, 7)]
        elif kind == "ul":
            flow.append(Paragraph(esc(v), bullet, bulletText="•"))
        else:
            flow.append(Paragraph(esc(v), {"h1": h1, "h2": h2}.get(kind, body)))

    def deco(c, d):
        c.saveState()
        c.setFont("Helvetica", 8)
        c.setFillGray(0.5)
        c.drawCentredString(letter[0] / 2, letter[1] - 0.5 * inch, SYN)
        c.drawCentredString(letter[0] / 2, 0.45 * inch, f"{SYN}  Page {d.page}")
        c.restoreState()
    SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.9 * inch, rightMargin=0.9 * inch, topMargin=0.85 * inch,
                      bottomMargin=0.8 * inch, title=h["title"], author=PEOPLE[h["author"]][0], subject=SYN,
                      invariant=1).build(flow, onFirstPage=deco, onLaterPages=deco)


def build_documents():
    folder = HERE / "documents"
    for old in folder.iterdir():
        old.unlink()
    for f in ("docs_a.txt", "docs_b.txt"):
        for head, body in blocks(f):
            h, r = header(head), Render()
            h["title"] = r(h["title"])
            h["meta"] = [(a, r(b)) for a, b in h["meta"]]
            blks = parse_md(r(body))
            (write_docx if h["file"].endswith(".docx") else write_pdf)(folder / h["file"], h, blks)
            d, hm = h["date"].split()
            add_item(f"rf-doc-{int(h['n']):02d}", "document", f"documents/{h['file']}", h["title"], h["author"], h["col"], iso(d, hm),
                     h["topics"], r, h.get("outcome"), h.get("planned", ""))
    import workbooks
    workbooks.build_all(folder, Render, add_item, iso, SYN)


def build_manifest():
    order = {"email": 0, "meeting": 1, "slack_message": 2, "document": 3}
    items.sort(key=lambda i: (order[i["type"]], i["id"]))
    man = {
        "synthetic": True, "notice": SYN, "company": "Refoldly",
        "calendar": {"rule": "Story day N is November N, 2026, America/New_York",
                     "launch": 10, "break": 13, "half_pause": [14, 19], "rollback": 20, "recovery": [21, 29], "fees_2": 30},
        "break_rule": {"metric": "checkout_completion_rate", "shown_as_effect": ["seller_payout_per_order"], "baseline_days": [3, 9],
                       "fires_at_drop": 0.15, "clears_within": 0.10, "clears_after_days_running": 2,
                       "note": "Off again on the second day in a row within 10%, so the alert is on for days 13 to 22."},
        "people": [{"key": k, "name": n, "title": t, "email": email(k), "persona": k in PERSONAS} for k, (n, t) in PEOPLE.items()],
        "simulated_news_file": "news_simulated.json",
        "collections": [{"id": c, "owner": PEOPLE[o][0], "name": n, "starting_level": lv, "marker_word": w, "clue": cl}
                        for c, (o, n, lv, w, cl) in COLLECTIONS.items()],
        "clues": [{"id": k, **v} for k, v in CLUES.items()],
        "shared_constants": CONST,
        "field_notes": {"outcome": "Set only where an item records something that was tried. Use it from outcome_day on, not before.",
                        "planned_days": "Later dates the item mentions as plans.",
                        "numbers": "Numbers taken from the database. key is defined in metrics.py.",
                        "assumptions": "Numbers stated by a person that aren't in the database."},
        "counts": {t: sum(i["type"] == t for i in items) for t in order},
        "items": items}
    (HERE / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build_emails()
    build_slack()
    build_meetings()
    build_documents()
    build_manifest()
    import press
    press.write(HERE)
    import answers
    answers.write(HERE, items)
    print({t: sum(i["type"] == t for i in items) for t in ("email", "meeting", "slack_message", "document")})
