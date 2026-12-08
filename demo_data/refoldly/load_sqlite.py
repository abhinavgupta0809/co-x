"""Load the 8 workbooks into one SQLite file, outside the repo by default. Synthetic data.

Run:  python load_sqlite.py [--out /some/path/refoldly.sqlite]
"""
import argparse
import datetime as dt
import sqlite3
import tempfile
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
TABLES = ["fee_policies", "users", "listings", "checkout_sessions", "orders", "payouts", "support_tickets", "app_events"]
DEFAULT = Path(tempfile.gettempdir()) / "refoldly_demo" / "refoldly.sqlite"
SQLTYPE = {"integer": "INTEGER", "real": "REAL", "text": "TEXT", "date": "TEXT", "datetime": "TEXT"}


def convert(v, ty):
    if v is None:
        return None
    if ty == "date":
        return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat()
    if ty == "datetime":
        return v.replace(microsecond=0).isoformat(sep=" ") if v.microsecond < 500000 else (
            v.replace(microsecond=0) + dt.timedelta(seconds=1)).isoformat(sep=" ")
    return int(v) if ty == "integer" else float(v) if ty == "real" else str(v)


def load(out=DEFAULT):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)
    con.execute("PRAGMA foreign_keys = ON")
    for t in TABLES:
        wb = load_workbook(HERE / "database" / f"{t}.xlsx", read_only=True, data_only=True)
        sch = [r for r in wb["schema"].iter_rows(min_row=2, values_only=True) if r[0] and r[1]]
        cols = [(r[0], r[1], r[2] or "") for r in sch]
        defs = []
        for c, ty, key in cols:
            d = f"{c} {SQLTYPE[ty]}"
            if key == "PK":
                d += " PRIMARY KEY"
            elif key.startswith("FK"):
                ref_t, ref_c = key[3:].split(".")
                d += f" REFERENCES {ref_t}({ref_c})"
            defs.append(d)
        con.execute(f"CREATE TABLE {t} ({', '.join(defs)})")
        rows = wb[t].iter_rows(values_only=True)
        header = [h for h in next(rows)]
        assert header == [c for c, _, _ in cols], f"{t}: header doesn't match the schema sheet"
        con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(cols))})",
                        ([convert(v, ty) for v, (_, ty, _) in zip(list(r) + [None] * len(cols), cols)] for r in rows))
    con.commit()
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    if bad:
        raise SystemExit(f"Foreign key problems: {bad[:5]}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT))
    print("Wrote", load(ap.parse_args().out))
