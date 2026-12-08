"""The break dashboard: when checkout completion breaks, Co-X writes up to 3
SQL queries about it, once per break, and they show at the top of the Data tab.

- Built lazily by the first request on a day the alert is on. One build at a
  time: a lock and a build thread per break, so five browsers asking at once
  start one build, and the others hear "building" and ask again.
- The model gets the schema as it stands on the break's first day (tables,
  columns, value lists from the day views and metric definitions, see
  catalog.day_schema: nothing that happens later), the broken metric, its
  baseline and its daily values. No documents, messages or names. The call counts toward the team's 300 answers
  a day and has the chat answer timeout (45 s).
- The model's output is untrusted data: at most 3 items, each with a title
  (cut to 80 characters), one SQL string and a chart. Every SQL string runs
  through the Data tab's runner (day views, authorizer, limits) unchanged;
  anything it refuses is dropped and recorded.
- If the model fails, times out, returns nothing valid, or every query is
  refused, the closest saved queries stand in (always, offline).
- Cached in `state` under break_dash:<start day> with the SQL, titles, charts,
  who wrote it and when. Results are re-run per request on the story day, so
  nothing after it shows. Admin reset clears the cache; a build that finishes
  after a reset is thrown away.
- Visibility: a query that reads a breakdown column (the runner's read log)
  is for tech and finance only. Anyone else sees the headline ones, or the
  saved headline queries if none of Co-X's are headline. "written_by" is per
  viewer: "cox" only when a query Co-X wrote is among what they see.
- A build whose save fails is kept in memory for that break and reset, so a
  broken save never sends later requests back to the model.
"""

import json
import logging
import re
import threading
from datetime import datetime, timezone
from functools import lru_cache

from app.chat.service import LimitReached, _run_with_timeout, answer_timeout, count_model_call
from app.datatab.catalog import can_see_splits, day_schema, is_split, query_by_id, run_saved
from app.datatab.runner import QueryError, QueryTimeout, column_kinds, run_query
from app.metrics import breaks
from app.metrics.series import BASELINE_DAYS, baseline, database_path, iso, series
from app.providers import get_provider
from app.store import repo
from app.store.db import app_engine

logger = logging.getLogger(__name__)

MAX_ITEMS = 3
MAX_TITLE = 80
MAX_SQL = 20_000
CHARTS = ("line", "bar", "table")
WAIT_S = 2.0            # how long a request waits on a build before saying "building"

METRIC = {"name": "Checkout completion rate",
          "definition": "completions / starts, same session_date, from checkout_sessions "
                        "(completions are rows with completed = 1)",
          "unit": "%"}

# The saved queries closest to a completion break, in order: the alert itself,
# then (tech and finance only) where it broke, then traffic, errors and rating.
FALLBACK = ("07_break_alert", "02_checkout_completion_by_app_version", "04_where_buyers_quit",
            "10_visits_errors_rating_by_day")

TAGS = {"cox": "Written by Co-X", "saved": "Saved query"}
NOTES = {
    "offline": "Offline, so these are the saved queries closest to this break.",
    "limit": "Co-X is at today's answer limit, so these are the saved queries closest "
             "to this break.",
    "failed": "Co-X couldn't write queries for this break, so these are the closest "
              "saved ones.",
    "timeout": "Co-X took too long writing queries for this break, so these are the "
               "closest saved ones.",
    "nothing_valid": "Co-X didn't write a query that could run, so these are the closest "
                     "saved ones.",
    "all_refused": "Every query Co-X wrote was refused, so these are the closest saved ones.",
    "headline_only": "These are the saved queries closest to this break.",
}

_lock = threading.Lock()
_threads: dict[int, threading.Thread] = {}


def model_timeout() -> float:
    return answer_timeout()


def _key(start: int) -> str:
    return repo.BREAK_DASH_PREFIX + str(start)


# --- what the model is given ---------------------------------------------

def schema_text(day: int) -> str:
    """Tables, columns and metric definitions as they stand on `day` (see
    catalog.day_schema): nothing hidden, nothing from later."""
    schema = day_schema(day)
    out = ["Tables (SQLite):"]
    for table, notes in schema["tables"].items():
        out.append("")
        out.append(f"{table}: {notes['about']}".rstrip(": "))
        for col, note in notes["columns"].items():
            bits = ", ".join(b for b in (note["type"], note["key"]) if b)
            about = note["description"].rstrip(".")
            line = f"- {col}" + (f" ({bits})" if bits else "") + (f": {about}" if about else "")
            if note["values"]:
                line += f". Values: {note['values']}"
            out.append(line)
    out += ["", "Metric definitions:"] + [f"- {name}: {text}" for name, text in schema["metrics"]]
    return "\n".join(out)


def model_inputs(start: int) -> dict:
    """The metric, its baseline and its daily values from the baseline's first
    day up to the break's start day. Whole-company numbers only."""
    first = BASELINE_DAYS[0]
    values = [(iso(d), round(v, 2)) for d, v in enumerate(series(breaks.METRIC, start), start=1)
              if d >= first and v is not None]
    return {"schema_text": schema_text(start), "metric": dict(METRIC),
            "baseline": baseline(breaks.METRIC), "values": values, "day": start}


# --- checking what comes back ---------------------------------------------

def clean_items(raw) -> list[dict]:
    """At most 3 {title, sql, chart} from untrusted model output. Items that
    aren't an object with a non-empty title and SQL string are dropped."""
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:MAX_ITEMS]:
        if not isinstance(item, dict):
            continue
        title, sql, chart = item.get("title"), item.get("sql"), item.get("chart")
        if not isinstance(title, str) or not isinstance(sql, str):
            continue
        title = " ".join(title.split())[:MAX_TITLE].strip()
        sql = sql.strip()
        if not title or not sql or len(sql) > MAX_SQL:
            continue
        out.append({"title": title, "sql": sql, "chart": chart if chart in CHARTS else None})
    return out


def _check(items: list[dict], start: int) -> tuple[list[dict], list[dict]]:
    """Run each through the runner on the start day. (kept, refused)."""
    kept, refused = [], []
    for item in items:
        try:
            result = run_query(item["sql"], start)
        except QueryError as error:
            refused.append({"title": item["title"], "sql": item["sql"], "reason": str(error)})
            continue
        kept.append({"title": item["title"], "sql": item["sql"],
                     "chart": item["chart"] or result["chart_hint"],
                     "split": is_split(result["read_columns"])})
    return kept, refused


# --- building ------------------------------------------------------------

def build(start: int) -> dict:
    """Ask the model once and check what it wrote. Never raises: anything that
    goes wrong ends in the saved-query fallback, with the reason recorded."""
    provider = get_provider()
    record = {"start_day": start, "items": [], "refused": [], "reason": None,
              "model": getattr(provider, "model", None), "tokens": None}
    if provider.name == "offline":
        record["reason"] = "offline"
    else:
        inputs = model_inputs(start)      # before counting: a failure here costs nothing
        try:
            count_model_call()
        except LimitReached:
            record["reason"] = "limit"
    if record["reason"] is None:
        try:
            raw = _run_with_timeout(lambda: provider.write_break_queries(
                inputs["schema_text"], inputs["metric"], inputs["baseline"],
                inputs["values"], inputs["day"]), model_timeout())
        except TimeoutError:
            record["reason"] = "timeout"
        except Exception as error:
            # The reason only, never the model's text.
            logger.warning("Break dashboard for day %s: the model call failed: %s",
                           start, type(error).__name__)
            record["reason"] = "failed"
        if record["reason"] is None:
            # Tokens come with this call's own result (None after a timeout).
            record["tokens"] = getattr(raw, "usage", None)
            items = clean_items(raw)
            kept, refused = _check(items, start)
            record["items"], record["refused"] = kept, refused
            if not kept:
                record["reason"] = "all_refused" if refused else "nothing_valid"
    record["written_by"] = "cox" if record["items"] else "saved"
    record["built_at"] = datetime.now(timezone.utc).isoformat()
    return record


# Builds whose save failed, by (start day, reset_gen), so a broken save can't
# send every later poll back to the model. A reset changes reset_gen.
_unsaved: dict[tuple[int, int], dict] = {}


def _build_and_save(start: int) -> None:
    engine = app_engine()
    gen = repo.get_reset_gen(engine)
    try:
        record = build(start)
    except Exception as error:     # build() handles the model; this is a last guard
        logger.warning("Break dashboard for day %s didn't build: %s", start, type(error).__name__)
        record = {"start_day": start, "items": [], "refused": [], "reason": "failed",
                  "model": None, "tokens": None, "written_by": "saved",
                  "built_at": datetime.now(timezone.utc).isoformat()}
    try:
        repo.put_state_unless_reset(engine, _key(start), json.dumps(record), gen)
    except Exception as error:
        logger.warning("Break dashboard for day %s didn't save: %s", start, type(error).__name__)
        _unsaved[(start, gen)] = record


def cached(start: int) -> dict | None:
    engine = app_engine()
    value = repo.get_state(engine, _key(start))
    if value:
        return json.loads(value)
    return _unsaved.get((start, repo.get_reset_gen(engine))) if _unsaved else None


def ensure(start: int, wait: float = WAIT_S) -> dict | None:
    """The cached dashboard for the break that started on `start`, building it
    if there's none. Waits up to `wait` seconds on a build; None while building."""
    record = cached(start)
    if record:
        return record
    with _lock:
        record = cached(start)
        if record:
            return record
        thread = _threads.get(start)
        if thread is None or not thread.is_alive():
            thread = threading.Thread(target=_build_and_save, args=(start,),
                                      name=f"cox-break-{start}", daemon=True)
            _threads[start] = thread
            thread.start()
    thread.join(wait)
    return cached(start)


def wait_for_builds(timeout: float) -> None:
    """Tests: wait for every build thread to end."""
    for thread in list(_threads.values()):
        thread.join(timeout)


# --- what a viewer sees --------------------------------------------------

_RATE = re.compile(r"pct|percent|rate|share", re.I)


def plot_column(columns: list[str], kinds: list[str]) -> str | None:
    """The number a chart draws: the first rate or percent column after the
    first, else None (the chart takes the first number)."""
    for name, kind in list(zip(columns, kinds))[1:]:
        if kind == "number" and _RATE.search(name):
            return name
    return None


# Model SQL results by (sql, day). Small: a result can be up to 2 MB, so 32
# of them stay under 64 MB; a miss just runs the query again.
@lru_cache(maxsize=32)
def _run(sql: str, day: int, db: str) -> dict:
    return run_query(sql, day)


def _cox_item(index: int, item: dict, day: int, role: str) -> dict | None:
    base = {"id": f"cox-{index + 1}", "title": item["title"], "sql": item["sql"],
            "chart": item["chart"], "default_chart": item["chart"], "y": None, "day": day,
            "source": "cox", "tag": TAGS["cox"], "split": bool(item["split"])}
    if base["split"] and not can_see_splits(role):
        return None
    try:
        result = _run(item["sql"], day, str(database_path()))
    except QueryError as error:
        why = "ran past the time limit" if isinstance(error, QueryTimeout) else "didn't run"
        return {**base, "columns": [], "rows": [], "kinds": [], "chart_hint": "table",
                "truncated": False, "error": f"This query {why} on this story day."}
    if is_split(result["read_columns"]) and not can_see_splits(role):
        return None
    kinds = column_kinds(result["rows"])
    return {**base, "split": base["split"] or is_split(result["read_columns"]),
            "columns": result["columns"], "rows": result["rows"], "kinds": kinds,
            "y": plot_column(result["columns"], kinds), "chart_hint": result["chart_hint"],
            "truncated": result["truncated"]}


def _saved_items(role: str, day: int) -> list[dict]:
    out = []
    for query_id in FALLBACK:
        query = query_by_id(query_id)
        if query is None or (query.split and not can_see_splits(role)) \
                or not query.available(day):
            continue
        result = run_saved(query, day)
        out.append({**result, "chart": query.chart_hint, "source": "saved",
                    "tag": TAGS["saved"]})
        if len(out) == MAX_ITEMS:
            break
    return out


def view(role: str, day: int, wait: float = WAIT_S) -> dict:
    """What `role` sees on story day `day`: {"on": False} with no alert,
    "building" while Co-X writes, else the charts, each re-run on `day`."""
    start = breaks.break_start(day)
    if start is None:
        return {"on": False, "day": day}
    head = {"on": True, "day": day, "start_day": start, "banner": breaks.banner(day)}
    record = ensure(start, wait)
    if record is None:
        return {**head, "status": "building"}
    items = [x for i, item in enumerate(record["items"])
             if (x := _cox_item(i, item, day, role)) is not None]
    note = None
    if not items:
        items = _saved_items(role, day)
        note = NOTES.get(record["reason"]) if record["written_by"] == "saved" \
            else NOTES["headline_only"]
    # Per viewer: "cox" only if a query Co-X wrote is among what this viewer sees.
    written_by = "cox" if any(i["source"] == "cox" for i in items) else "saved"
    return {**head, "status": "ready", "written_by": written_by,
            "built_at": record["built_at"], "note": note, "items": items}
