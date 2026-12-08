"""Past-work finder (spec section 9): code only, scoped to the viewer's personal
room, results are documents with an authored outcome."""

import json
from pathlib import Path

import pytest

from conftest import REPO_ROOT

DRAFT = "Fees 2.0: sellers pay a flat fee and buyers pay none. Rollback if checkout drops."
MEMO = "rf-doc-06"


def _manifest():
    items = json.loads(Path(REPO_ROOT / "demo_data/refoldly/manifest.json").read_text())["items"]
    return {i["id"]: i for i in items}


MANIFEST = _manifest()


@pytest.fixture
def boom(monkeypatch):
    """The provider must never write or embed for the finder."""
    from app.providers import get_provider

    provider = get_provider()
    calls = []
    for name in ("complete", "synthesize"):
        monkeypatch.setattr(provider, name, lambda *a, _n=name, **k: calls.append(_n), raising=False)
    return calls


def find(team, who, text=DRAFT):
    r = team.c[who].post("/finder", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["results"]


def test_theo_misses_the_private_memo_until_dalia_shares_it(team, boom):
    team.day(30)
    baseline = find(team, "theo")
    assert MEMO not in [r["id"] for r in baseline]
    assert not any(r["is_new"] for r in baseline)     # the first call is a silent baseline
    team.share("dalia", "mkt-rival-memo")
    results = find(team, "theo")
    assert results[0]["id"] == MEMO
    assert results[0]["is_new"] is True
    assert not any(r["is_new"] for r in results[1:])  # everything else was already there
    assert boom == []


def test_first_call_is_a_baseline_even_for_an_unrelated_draft(team):
    team.day(30)
    assert find(team, "theo", "Lunch menu for the offsite on Friday") == []
    assert not any(r["is_new"] for r in find(team, "theo"))


def test_a_result_is_new_once_then_not(team):
    team.day(30)
    find(team, "theo")
    team.share("dalia", "mkt-rival-memo")
    assert find(team, "theo")[0]["is_new"] is True
    assert not any(r["is_new"] for r in find(team, "theo"))
    # another member's first call is their own baseline
    assert not any(r["is_new"] for r in find(team, "ishan"))


def test_an_outcome_that_arrives_with_the_day_is_new(team):
    team.day(12)
    find(team, "dalia")
    team.day(30)
    again = find(team, "dalia")
    assert any(r["is_new"] for r in again)   # outcomes reached between day 12 and 30


def test_empty_outcome_day_does_not_qualify(team, monkeypatch):
    from app.finder import service

    real = service._documents

    def blanked(scope):
        docs = real(scope)
        for doc in docs.values():
            doc["meta"] = {**doc["meta"], "outcome_day": ""}
        return docs

    monkeypatch.setattr(service, "_documents", blanked)
    team.day(30)
    assert find(team, "theo") == []


def test_dalia_sees_her_own_private_memo(team):
    team.day(30)
    assert MEMO in [r["id"] for r in find(team, "dalia")]


def test_results_have_outcome_and_are_final_by_the_day(team):
    team.day(30)
    results = find(team, "theo")
    assert 0 < len(results) <= 5
    for r in results:
        assert set(r) == {"id", "title", "outcome", "owner", "link", "is_new"}
        assert r["outcome"] in {"worked", "failed", "reversed", "ignored"}
        assert MANIFEST[r["id"]]["outcome_day"] <= 30
        assert r["link"].startswith("/app/#sources?chunk=") and r["link"].endswith("_chunk_0")
    assert len({r["id"] for r in results}) == len(results)


def test_outcome_not_yet_reached_does_not_qualify(team):
    team.day(12)   # doc-01's outcome (reversed) comes on day 20
    ids = [r["id"] for r in find(team, "dalia")]
    assert "rf-doc-01" not in ids
    for i in ids:
        assert MANIFEST[i]["outcome_day"] <= 12


def test_fees_and_sellers_returns_the_retro_on_day_30(team):
    team.day(30)
    ids = [r["id"] for r in find(team, "theo", "Fees for sellers, next version")]
    assert "rf-doc-11" in ids


def test_unrelated_draft_returns_nothing(team):
    team.day(30)
    assert find(team, "theo", "Lunch menu for the offsite on Friday") == []
    assert find(team, "theo", "") == []


def test_admin_gets_403_and_anon_401(team, anon_client):
    from fastapi.testclient import TestClient
    from conftest import sign_in
    from app.main import app

    with TestClient(app) as admin:
        sign_in(admin, "admin")
        assert admin.post("/finder", json={"text": DRAFT}).status_code == 403
    assert anon_client.post("/finder", json={"text": DRAFT}).status_code == 401


def test_admin_reset_clears_seen(team):
    from app.store import repo
    from app.store.db import app_engine

    team.day(30)
    find(team, "theo")
    team.share("dalia", "mkt-rival-memo")
    assert find(team, "theo")[0]["is_new"]
    repo.reset(app_engine())
    repo.set_day(app_engine(), 30)
    assert not any(r["is_new"] for r in find(team, "theo"))    # a fresh baseline


def test_input_size_is_capped(team):
    ok = team.c["theo"].post("/finder", json={"text": "fees " * 4000})
    assert ok.status_code == 200
    assert team.c["theo"].post("/finder", json={"text": "a" * 20_000}).status_code == 200
    assert team.c["theo"].post("/finder", json={"text": "a" * 20_001}).status_code == 422
