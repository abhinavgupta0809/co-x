"""Daily metrics, the break rule and the headline numbers chat may see.

Literals come from docs/refoldly-situation.md section 5 and the Task 5 brief.
Everything reads prebuilt/refoldly.sqlite, read-only.
"""

import sqlite3

import pytest

from app.metrics import HEADLINE, alert_on, baseline, pick_headline, series
from app.metrics.series import connect

SPLIT_WORDS = ("4.2", "4.1", "ios", "android", "payment", "group", "version", "platform",
               "step", "segment")
SPLIT_QUESTIONS = ["Which app version dropped?", "Where do buyers quit?", "Is it iOS or Android?",
                   "Which platform?", "Did the payment step break?", "How did group B do?",
                   "Which segment fell?"]


def test_alert_is_on_for_days_13_to_22():
    assert [d for d in range(1, 31) if alert_on(d)] == list(range(13, 23))


def test_completion_on_the_break_day_and_its_baseline():
    assert round(series("completion", 13)[-1], 1) == 48.1
    assert round(baseline("completion"), 1) == 62.0


def test_payout_per_order():
    assert round(series("payout_per_order", 30)[-1], 2) == 31.86
    assert round(series("payout_per_order", 13)[-1], 2) == 26.27


def test_nothing_after_the_story_day():
    assert len(series("orders", 9)) == 9
    assert series("orders", 13)[:9] == series("orders", 9)


def test_unknown_series_is_an_error():
    with pytest.raises(KeyError):
        series("no_such_metric", 9)


@pytest.mark.parametrize("day", [0, 31])
def test_day_out_of_range_is_an_error(day):
    with pytest.raises(ValueError):
        series("orders", day)


def test_database_is_opened_read_only():
    conn = connect()
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE should_fail (a)")
    finally:
        conn.close()


def test_headline_is_the_ten_whole_company_numbers():
    assert set(HEADLINE) == {
        "completion", "payout_per_order", "orders", "item_price", "fee_revenue",
        "refunds", "rating", "tickets", "signups", "visits",
    }


@pytest.mark.parametrize("day", [13, 20])
@pytest.mark.parametrize("question", SPLIT_QUESTIONS)
def test_pick_headline_never_reveals_a_split(question, day):
    # Chat sees headline series only. Numbers are checked by the series test
    # above; here the words: no pick names, labels or cites a split.
    for pick in pick_headline(question, day):
        assert pick["name"] in HEADLINE
        words = " ".join((pick["name"], pick["label"], pick["cite"])).lower()
        assert not any(w in words for w in SPLIT_WORDS), words


def test_pick_headline_completion_is_in_percent_like_the_dashboard():
    (completion,) = pick_headline("Where do buyers quit?", 13)
    assert completion["unit"] == "percent"
    assert completion["values"][-1] == 48.1
    assert completion["baseline"] == 62.0


def test_pick_headline_shape_and_cite():
    picked = pick_headline("Why did seller earnings fall after we cut seller fees?", 13)
    assert 1 <= len(picked) <= 3
    assert {p["name"] for p in picked} <= set(HEADLINE)
    payout = next(p for p in picked if p["name"] == "payout_per_order")
    assert set(payout) >= {"name", "label", "values", "baseline", "cite"}
    assert payout["cite"] == "Data: payout per order, days 3 to 13"
    assert len(payout["values"]) == 11            # days 3 to 13
    assert payout["values"][-1] == 26.27
    assert payout["baseline"] == 32.6


def test_pick_headline_takes_at_most_three():
    question = "orders, refunds, rating, visits, sign-ups and support tickets?"
    assert len(pick_headline(question, 20)) == 3


def test_pick_headline_unrelated_question_gives_nothing():
    assert pick_headline("Who is coming to the offsite?", 13) == []


def test_pick_headline_reads_only_up_to_the_story_day():
    (completion,) = pick_headline("Where do buyers quit?", 9)
    assert completion["name"] == "completion"
    assert completion["cite"] == "Data: checkout completion, days 3 to 9"
    assert len(completion["values"]) == 7
