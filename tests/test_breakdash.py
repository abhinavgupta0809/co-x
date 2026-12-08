"""Break dashboard: Co-X writes up to 3 queries once per break, cached by the
break's start day, re-run per request against the story day through the
Data tab's runner. Every test here is offline; the model is a fake behind
the provider seam.
"""

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import CODES, DEMO_DATA
from test_datatab import _h, assert_nothing_after

REPO_ROOT = Path(__file__).resolve().parent.parent

HEADLINE_SQL = ("SELECT session_date, COUNT(*) AS starts, "
                "ROUND(100.0 * SUM(completed) / COUNT(*), 1) AS completion_pct "
                "FROM checkout_sessions GROUP BY session_date ORDER BY session_date")
SPLIT_SQL = ("SELECT session_date, app_version, "
             "ROUND(100.0 * SUM(completed) / COUNT(*), 1) AS completion_pct "
             "FROM checkout_sessions GROUP BY session_date, app_version "
             "ORDER BY session_date, app_version")
TICKETS_SQL = ("SELECT topic, COUNT(*) AS tickets FROM support_tickets "
               "GROUP BY topic ORDER BY tickets DESC")
FALLBACK_HEADLINE = ["07_break_alert", "10_visits_errors_rating_by_day"]
FALLBACK_SPLIT_ROLE = ["07_break_alert", "02_checkout_completion_by_app_version",
                       "04_where_buyers_quit"]


class Fake:
    name = "fake"
    model = "fake-1"

    def __init__(self, items="default", error=None, delay=0.0):
        self.items = items if items != "default" else [
            {"title": "Completion by day", "sql": HEADLINE_SQL, "chart": "line"},
            {"title": "Completion by app version", "sql": SPLIT_SQL, "chart": "line"},
        ]
        self.error = error
        self.delay = delay
        self.calls = []

    def write_break_queries(self, schema_text, metric, baseline, values, day):
        self.calls.append({"schema_text": schema_text, "metric": metric, "baseline": baseline,
                           "values": values, "day": day})
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.items


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("COX_PROVIDER", "offline")
    monkeypatch.setenv("COX_STORAGE", str(tmp_path / "storage"))
    monkeypatch.setenv("COX_DATABASE_URL", f"sqlite:///{tmp_path / 'state.db'}")
    monkeypatch.setenv("COX_DEMO_DATA", str(DEMO_DATA))
    monkeypatch.setenv("COX_PREBUILT", "")
    monkeypatch.setenv("COX_CODE_HASHES", ",".join(f"{k}:{_h(c)}" for k, c in CODES.items()))
    from app.api import session as api_session
    from app.providers import get_provider
    from app.store import db, repo
    db._ready.clear()
    api_session.clear_rate_limit()
    get_provider.cache_clear()
    repo.ensure_ready(db.app_engine())
    yield tmp_path
    db._ready.clear()
    api_session.clear_rate_limit()
    get_provider.cache_clear()


@pytest.fixture
def fake(env, monkeypatch):
    provider = Fake()
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    return provider


def set_day(day):
    from app.store import repo
    from app.store.db import app_engine
    repo.set_day(app_engine(), day)


def view(role, day, wait=10.0):
    from app import breakdash
    return breakdash.view(role, day, wait=wait)


def ids(result):
    return [i["id"] for i in result["items"]]


def team_answers_today():
    from sqlalchemy import func, select
    from app.chat.service import calendar_day
    from app.store import schema as t
    from app.store.db import app_engine
    with app_engine().connect() as conn:
        return conn.execute(select(func.coalesce(func.sum(t.usage.c.answers), 0))
                            .where(t.usage.c.day == calendar_day())).scalar()


def cached(start=13):
    from app.store import repo
    from app.store.db import app_engine
    value = repo.get_state(app_engine(), repo.BREAK_DASH_PREFIX + str(start))
    return json.loads(value) if value else None


# --- when it shows -------------------------------------------------------

def test_break_start_follows_the_alert():
    from app.metrics.breaks import break_start
    assert [break_start(d) for d in (9, 12)] == [None, None]
    assert [break_start(d) for d in (13, 17, 22)] == [13, 13, 13]
    assert break_start(23) is None


def test_no_alert_means_no_dashboard_and_no_build(fake):
    for day in (9, 12, 23):
        assert view("tech", day) == {"on": False, "day": day}
    assert fake.calls == []
    assert cached() is None


# --- building once -------------------------------------------------------

def test_a_break_builds_once_and_is_cached(fake):
    first = view("tech", 13)
    assert first["on"] and first["status"] == "ready"
    assert first["written_by"] == "cox" and first["start_day"] == 13
    again = view("product", 15)
    assert len(fake.calls) == 1
    assert again["built_at"] == first["built_at"]
    record = cached(13)
    assert [i["sql"] for i in record["items"]] == [HEADLINE_SQL, SPLIT_SQL]
    assert record["items"][0]["title"] == "Completion by day"
    assert record["items"][0]["chart"] == "line"
    assert record["written_by"] == "cox" and record["built_at"]


def test_concurrent_first_requests_build_once(env, monkeypatch):
    provider = Fake(delay=0.4)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    out = []

    def hit(role):
        out.append(view(role, 13, wait=10.0))

    threads = [threading.Thread(target=hit, args=(r,))
               for r in ("ceo", "product", "tech", "marketing", "finance")]
    for th in threads:
        th.start()
    for th in threads:
        th.join(20)
    assert len(provider.calls) == 1
    assert len(out) == 5 and all(r["status"] == "ready" for r in out)
    assert len({r["built_at"] for r in out}) == 1


def test_others_see_building_while_co_x_writes(env, monkeypatch):
    from app import breakdash
    release = threading.Event()

    class Slow(Fake):
        def write_break_queries(self, *args):
            release.wait(10)
            return super().write_break_queries(*args)

    provider = Slow()
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    first = breakdash.view("tech", 13, wait=0.05)
    assert first == {"on": True, "status": "building", "day": 13, "start_day": 13,
                     "banner": first["banner"]}
    assert breakdash.view("product", 13, wait=0.05)["status"] == "building"
    release.set()
    assert breakdash.view("product", 13, wait=10)["status"] == "ready"
    assert len(provider.calls) == 1


def test_each_build_counts_one_answer_toward_the_team_total(fake):
    before = team_answers_today()
    view("tech", 13)
    view("ceo", 14)
    assert team_answers_today() == before + 1


def test_past_the_team_limit_it_uses_saved_queries_without_calling(fake):
    from app.chat import service
    from app.store import schema as t
    from app.store.db import app_engine
    with app_engine().begin() as conn:
        conn.execute(t.usage.insert().values(member_key="x", day=service.calendar_day(),
                                             answers=service.TEAM_DAILY, web_calls=0))
    result = view("tech", 13)
    assert fake.calls == []
    assert result["written_by"] == "saved"
    assert ids(result) == FALLBACK_SPLIT_ROLE


# --- what the model gets -------------------------------------------------

def test_the_model_gets_schema_and_metric_only(fake):
    view("tech", 13)
    call = fake.calls[0]
    schema = call["schema_text"]
    for table in ("fee_policies", "users", "listings", "checkout_sessions", "orders",
                  "payouts", "support_tickets", "app_events"):
        assert table in schema
    assert "completed" in schema and "abandoned_step" in schema
    assert "Checkout completion rate" in schema       # the metric definitions
    assert call["metric"]["name"] == "Checkout completion rate"
    assert round(call["baseline"], 1) == 62.0
    assert call["day"] == 13
    assert [d for d, _ in call["values"]] == [f"2026-11-{d:02d}" for d in range(3, 14)]
    # The end-of-month payout status is hidden from queries, so it isn't offered either.
    assert "| status" not in schema
    _assert_no_document_text_or_names(json.dumps(call))


def test_the_openai_prompt_holds_schema_and_metric_only(fake):
    from app.providers.openai_provider import _break_queries_prompt
    view("tech", 13)
    call = fake.calls[0]
    prompt = _break_queries_prompt(call["schema_text"], call["metric"], call["baseline"],
                                   call["values"], call["day"])
    assert call["schema_text"] in prompt
    for rule in ("SELECT only", "One statement", "NATURAL", "USING", "ON",
                 "first column", "JSON"):
        assert rule in prompt
    assert "62.0" in prompt and "Nov 13" in prompt
    assert "\u2014" not in prompt
    _assert_no_document_text_or_names(prompt)
    # Nothing that happens after the break's first day.
    _assert_nothing_later(prompt, 13)


def _assert_nothing_later(text, day):
    import re
    for d in range(day + 1, 31):
        assert f"Nov {d}" not in text and f"2026-11-{d:02d}" not in text, d
    assert not re.search(r"2026-11-1[4-9]|2026-11-[23]\d", text) or day >= 14
    for word in ("rebate", "paus", "batch"):
        assert word not in text.lower(), word
    assert "Nov 30" not in text
    # policy_id's whole-month range (policies 3 to 5 start Nov 14 and Nov 20).
    # csat's "Score from 1 to 5" is a scale, not a later value, so it stays.
    assert "Policy period id. Values: 1 to 5" not in text


@pytest.mark.parametrize("day", [10, 13, 16])
def test_the_schema_the_model_gets_stops_at_its_day(env, day):
    from app.breakdash import schema_text
    text = schema_text(day)
    _assert_nothing_later(text, day)
    assert "Values: 2026-11-01 to 2026-11-%02d" % day in text     # session_date, from the view
    policies = {10: "1, 2", 13: "1, 2", 16: "1, 2, 3, 4"}[day]
    assert f"- policy_id (integer, PK): Policy period id. Values: {policies}" in text.splitlines()
    assert "- fee_group (text): Buyer group for fee tests. Values: A, B, nullable" in text.splitlines()


def test_the_schema_shows_later_notes_once_they_are_true(env):
    from app.breakdash import schema_text
    late = schema_text(22)
    assert "B was paused Nov 14 to 19" in late
    assert "plus one rebate row" in late and "Values: rebate, sale" in late


def _assert_no_document_text_or_names(text):
    from app.store.repo import MEMBERS
    for key, name, title, _ in MEMBERS:
        assert name not in text and name.split()[0] not in text and title not in text
    # Chat messages, emails, document titles: none of it.
    slack = json.loads((DEMO_DATA / "slack_messages.json").read_text())
    emails = json.loads((DEMO_DATA / "emails.json").read_text())
    samples = []
    for item in _walk(slack) + _walk(emails):
        if len(item) > 40:
            samples.append(item[:40])
    assert samples, "no sample text found"
    for s in samples:
        assert s not in text
    for doc in (DEMO_DATA / "documents").iterdir():
        assert doc.stem not in text and doc.stem.replace("_", " ") not in text


def _walk(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _walk(v)]
    if isinstance(value, list):
        return [s for v in value for s in _walk(v)]
    return []


# sha256 of each existing prompt builder's source, as it was before the break
# dashboard (commit 0c94310). Adding the break prompt must leave them byte-identical.
PROMPT_BUILDERS = {
    "extract_graph": "103c4146f81a91204ba3189e066f24d22122f4af011c0850042a8af19d8d43ff",
    "synthesize": "13f01c9f71472b2ff6f800dd1f0fe072c16f1e13a0f7b76ddc4256fef02c2796",
    "_synthesize_with_context": "9afd9782694325a5ac9106c90fcbcb77f7ad53eeb83f09404323eb562dada191",
    # Rule 7 (why questions, main ask) reworded in Task 17 and its fix round 1.
    "_context_prompt": "59a71248548a30995c8e311ccc89f0f388f9c86891a8baf406fac707c5b02648",
    "_normalize_brief": "5a40547eaecf24aa4ada230ef28fc1358d79e61ea974f8a84e70e516f6c906fa",
}


def test_the_existing_prompts_are_untouched():
    import ast
    import hashlib
    source = (REPO_ROOT / "app" / "providers" / "openai_provider.py").read_text()
    found = {node.name: hashlib.sha256(ast.get_source_segment(source, node).encode()).hexdigest()
             for node in ast.walk(ast.parse(source))
             if isinstance(node, ast.FunctionDef) and node.name in PROMPT_BUILDERS}
    assert found == PROMPT_BUILDERS


# --- bad SQL, failures and the fallback ---------------------------------

BAD_SQL = {
    "write": "DELETE FROM orders",
    "attach": "ATTACH DATABASE 'x.db' AS x",
    "unknown table": "SELECT * FROM secrets",
    "two statements": "SELECT 1 AS a; SELECT 2 AS b",
    "natural join": "SELECT o.order_date, COUNT(*) FROM orders o NATURAL JOIN payouts p GROUP BY 1",
    "pragma": "PRAGMA table_info(orders)",
}


@pytest.mark.parametrize("kind", sorted(BAD_SQL))
def test_bad_sql_is_refused_and_falls_back(env, monkeypatch, kind):
    provider = Fake(items=[{"title": f"Bad {kind}", "sql": BAD_SQL[kind], "chart": "table"}])
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    result = view("tech", 13)
    assert result["written_by"] == "saved"
    assert ids(result) == FALLBACK_SPLIT_ROLE
    assert all(i["source"] == "saved" and i["tag"] == "Saved query" for i in result["items"])
    record = cached(13)
    assert record["items"] == []
    assert record["refused"][0]["sql"] == BAD_SQL[kind]
    assert record["refused"][0]["reason"]
    assert record["reason"] == "all_refused"


def test_one_bad_query_is_dropped_and_the_rest_kept(env, monkeypatch):
    provider = Fake(items=[{"title": "Bad", "sql": BAD_SQL["write"], "chart": "table"},
                           {"title": "Completion by day", "sql": HEADLINE_SQL, "chart": "line"}])
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    result = view("product", 13)
    assert result["written_by"] == "cox"
    assert [i["title"] for i in result["items"]] == ["Completion by day"]
    assert result["items"][0]["tag"] == "Written by Co-X"
    assert len(cached(13)["refused"]) == 1


@pytest.mark.parametrize("error", [RuntimeError("boom"), ValueError("not JSON")])
def test_a_model_failure_falls_back(env, monkeypatch, error):
    provider = Fake(error=error)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    result = view("product", 13)
    assert result["written_by"] == "saved" and ids(result) == FALLBACK_HEADLINE
    assert cached(13)["reason"] == "failed"


def test_a_model_timeout_falls_back(env, monkeypatch):
    monkeypatch.setenv("COX_ANSWER_TIMEOUT", "0.2")
    provider = Fake(delay=2.0)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    started = time.monotonic()
    result = view("product", 13)
    assert time.monotonic() - started < 1.9
    assert result["written_by"] == "saved"
    assert cached(13)["reason"] == "timeout"


def test_the_break_call_times_out_at_45_seconds_by_default(monkeypatch):
    from app import breakdash
    monkeypatch.delenv("COX_ANSWER_TIMEOUT", raising=False)
    assert breakdash.model_timeout() == 45.0


@pytest.mark.parametrize("items", [[], None, "not a list", [1, 2], [{"title": "x"}],
                                   [{"title": "", "sql": HEADLINE_SQL}],
                                   [{"title": "x", "sql": ""}],
                                   [{"title": 5, "sql": HEADLINE_SQL}]])
def test_nothing_valid_falls_back(env, monkeypatch, items):
    provider = Fake(items=items)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    result = view("ceo", 13)
    assert result["written_by"] == "saved" and ids(result) == FALLBACK_HEADLINE
    assert cached(13)["reason"] == "nothing_valid"


def test_model_output_is_trimmed_to_three_items_and_80_char_titles(env, monkeypatch):
    long_title = "Why " + "x" * 200
    items = [{"title": long_title, "sql": HEADLINE_SQL, "chart": "pie"}] + [
        {"title": f"Q{i}", "sql": HEADLINE_SQL, "chart": "line"} for i in range(5)]
    provider = Fake(items=items)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    view("ceo", 13)
    record = cached(13)
    assert len(record["items"]) == 3
    assert len(record["items"][0]["title"]) <= 80
    assert record["items"][0]["chart"] == "line"     # "pie" isn't a chart: the runner's hint


def test_the_offline_provider_always_uses_saved_queries(env):
    from app.providers.offline_provider import OfflineProvider
    assert OfflineProvider().write_break_queries("schema", {}, 62.0, [], 13) == []
    result = view("tech", 13)
    assert result["written_by"] == "saved"
    assert cached(13)["reason"] == "offline"
    assert ids(result) == FALLBACK_SPLIT_ROLE
    assert ids(view("product", 13)) == FALLBACK_HEADLINE


def test_openai_output_is_parsed_strictly(monkeypatch):
    from app.providers.openai_provider import OpenAIProvider
    provider = OpenAIProvider()
    usage = {"input_tokens": 10, "output_tokens": 20}
    replies = iter([
        '{"queries": [{"title": "A", "sql": "SELECT 1", "chart": "table"}]}',
        '```json\n[{"title": "B", "sql": "SELECT 2", "chart": "bar"}]\n```',
        "Here are some queries: SELECT 1",
        '{"nope": 1}',
    ])
    monkeypatch.setattr(provider, "_respond", lambda prompt: (next(replies), usage))
    args = ("schema", {"name": "m", "definition": "d"}, 62.0, [("2026-11-13", 40.0)], 13)
    first = provider.write_break_queries(*args)
    assert first == [{"title": "A", "sql": "SELECT 1", "chart": "table"}]
    assert first.usage == usage
    assert provider.write_break_queries(*args)[0]["title"] == "B"
    with pytest.raises(ValueError):
        provider.write_break_queries(*args)
    with pytest.raises(ValueError):
        provider.write_break_queries(*args)


# --- who sees what -------------------------------------------------------

def test_split_queries_are_for_tech_and_finance_only(fake):
    for role in ("tech", "finance"):
        result = view(role, 13)
        assert [i["title"] for i in result["items"]] == ["Completion by day",
                                                         "Completion by app version"]
        assert [i["split"] for i in result["items"]] == [False, True]
    for role in ("ceo", "product", "marketing", "admin"):
        result = view(role, 13)
        assert [i["title"] for i in result["items"]] == ["Completion by day"]
        assert not any(i["split"] for i in result["items"])
        assert "app_version" not in json.dumps(result["items"])
    assert len(fake.calls) == 1


def test_with_only_split_queries_others_see_saved_headline_ones(env, monkeypatch):
    provider = Fake(items=[{"title": "Completion by app version", "sql": SPLIT_SQL,
                            "chart": "line"}])
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    tech = view("tech", 13)
    assert tech["written_by"] == "cox" and [i["source"] for i in tech["items"]] == ["cox"]
    theo = view("product", 13)
    assert ids(theo) == FALLBACK_HEADLINE
    assert all(i["tag"] == "Saved query" and not i["split"] for i in theo["items"])
    # The header follows what this viewer sees, not the build.
    assert theo["written_by"] == "saved"
    assert theo["note"] == "These are the saved queries closest to this break."


def test_split_is_decided_by_what_the_query_reads_not_its_title(env, monkeypatch):
    sneaky = ("SELECT session_date, COUNT(*) AS starts FROM checkout_sessions "
              "WHERE platform = 'ios' GROUP BY session_date")
    provider = Fake(items=[{"title": "Starts by day", "sql": sneaky, "chart": "line"}])
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    assert ids(view("product", 13)) == FALLBACK_HEADLINE
    assert [i["title"] for i in view("tech", 13)["items"]] == ["Starts by day"]


# --- the story day -------------------------------------------------------

@pytest.mark.parametrize("day", [13, 15, 22])
def test_nothing_after_the_story_day(fake, day):
    view("tech", 13)
    result = view("tech", day)
    assert result["day"] == day
    for item in result["items"]:
        assert item["day"] == day
        assert_nothing_after(item, day)
    rows = result["items"][0]["rows"]
    assert rows[-1][0] == f"2026-11-{day:02d}"
    assert len(fake.calls) == 1


def test_day_12_hides_it_and_13_shows_the_cached_one(fake):
    first = view("tech", 13)
    assert view("tech", 12) == {"on": False, "day": 12}
    back = view("tech", 13)
    assert back["built_at"] == first["built_at"]
    assert ids(back) == ids(first)
    assert len(fake.calls) == 1


def test_reset_clears_the_cached_dashboard(fake):
    from app.store import repo
    from app.store.db import app_engine
    view("tech", 13)
    assert cached(13) is not None
    repo.reset(app_engine())
    assert cached(13) is None
    view("tech", 13)
    assert len(fake.calls) == 2


def test_a_build_that_finishes_after_a_reset_is_thrown_away(env, monkeypatch):
    from app import breakdash
    from app.store import repo
    from app.store.db import app_engine
    release = threading.Event()

    class Slow(Fake):
        def write_break_queries(self, *args):
            release.wait(10)
            return super().write_break_queries(*args)

    provider = Slow()
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    assert breakdash.view("tech", 13, wait=0.05)["status"] == "building"
    repo.reset(app_engine())
    release.set()
    breakdash.wait_for_builds(10)
    assert cached(13) is None


# --- HTTP ----------------------------------------------------------------

@pytest.fixture
def clients(fake):
    from contextlib import ExitStack
    from app.main import app
    with ExitStack() as stack:
        out = {}
        for who in ("theo", "ishan", "admin"):
            c = stack.enter_context(TestClient(app))
            assert c.post("/join", json={"code": CODES[who]}).status_code == 200
            out[who] = c
        yield out


def test_break_route(clients, fake):
    assert clients["theo"].get("/data/break").json() == {"on": False, "day": 9}
    set_day(13)
    theo = clients["theo"].get("/data/break").json()
    assert theo["on"] and theo["status"] in ("ready", "building")
    deadline = time.monotonic() + 10
    while theo["status"] == "building" and time.monotonic() < deadline:
        time.sleep(0.1)
        theo = clients["theo"].get("/data/break").json()
    assert [i["title"] for i in theo["items"]] == ["Completion by day"]
    assert theo["items"][0]["tag"] == "Written by Co-X"
    assert theo["banner"].startswith("Checkout completion is")
    ishan = clients["ishan"].get("/data/break").json()
    assert [i["split"] for i in ishan["items"]] == [False, True]
    admin = clients["admin"].get("/data/break").json()
    assert not any(i["split"] for i in admin["items"])
    assert len(fake.calls) == 1


def test_break_route_needs_a_session(env):
    from app.main import app
    with TestClient(app) as c:
        assert c.get("/data/break").status_code == 401


def test_a_chart_plots_the_rate_when_there_is_one():
    from app.breakdash import plot_column
    assert plot_column(["v", "baseline_starts", "baseline_rate_pct", "recent_rate_pct"],
                       ["text", "number", "number", "number"]) == "baseline_rate_pct"
    assert plot_column(["day", "starts", "completions"], ["date", "number", "number"]) is None
    assert plot_column(["rate", "n"], ["text", "number"]) is None


def test_co_x_items_carry_the_rate_column_to_plot(fake):
    item = view("tech", 13)["items"][0]
    assert item["columns"] == ["session_date", "starts", "completion_pct"]
    assert item["y"] == "completion_pct"


# --- fix round 1 ----------------------------------------------------------

def test_tokens_come_from_the_call_and_none_after_a_timeout(env, monkeypatch):
    from app.providers.openai_provider import BreakQueries
    provider = Fake(items=BreakQueries(Fake().items, {"input_tokens": 7, "output_tokens": 9}))
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    view("tech", 13)
    assert cached(13)["tokens"] == {"input_tokens": 7, "output_tokens": 9}


def test_no_tokens_recorded_after_a_timeout(env, monkeypatch):
    from app.providers.openai_provider import BreakQueries
    monkeypatch.setenv("COX_ANSWER_TIMEOUT", "0.2")
    provider = Fake(items=BreakQueries([], {"input_tokens": 7, "output_tokens": 9}), delay=1.0)
    monkeypatch.setattr("app.breakdash.get_provider", lambda: provider)
    view("tech", 13)
    assert cached(13)["reason"] == "timeout" and cached(13)["tokens"] is None


def test_nothing_is_counted_when_the_inputs_fail(fake, monkeypatch):
    before = team_answers_today()

    def broken(start):
        raise RuntimeError("no schema")

    monkeypatch.setattr("app.breakdash.model_inputs", broken)
    result = view("tech", 13)
    assert result["written_by"] == "saved"
    assert fake.calls == [] and team_answers_today() == before


def test_a_failed_save_does_not_call_the_model_again(fake, monkeypatch):
    from app.store import repo

    def broken(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repo, "put_state_unless_reset", broken)
    first = view("tech", 13)
    assert first["status"] == "ready" and first["written_by"] == "cox"
    again = view("ceo", 14)
    assert again["status"] == "ready" and again["built_at"] == first["built_at"]
    assert len(fake.calls) == 1
    # A reset still starts over.
    monkeypatch.undo()
    monkeypatch.setattr("app.breakdash.get_provider", lambda: fake)
    from app.store.db import app_engine
    repo.reset(app_engine())
    view("tech", 13)
    assert len(fake.calls) == 2



def test_the_fallback_offers_only_queries_available_on_the_day(env):
    from app import breakdash
    from app.datatab.catalog import query_by_id
    for day in (13, 16, 22):
        for role in ("tech", "product"):
            assert all(query_by_id(i["id"]).available(day)
                       for i in breakdash._saved_items(role, day))
