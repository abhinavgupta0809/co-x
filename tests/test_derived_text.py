"""Derived text follows its sources (spec section 6), plus the plan's Review
Focus items 1, 2, 4 and 5 for chat.

These use the real offline provider unless a test needs to act in the middle
of an answer, so the hidden text is real quoted document text.
"""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from conftest import MEMBER_KEYS, sign_in

HIDDEN = "Hidden: a source was un-shared"
NOTHING = "Nothing shared with this room covers that."
FEE_QUESTION = "What did the fee model assume about conversion?"


class Spy:
    """The offline provider, recording the context it was given."""

    name = "offline"
    model = "spy"

    def __init__(self, hook=None):
        from app.providers.offline_provider import OfflineProvider

        self.real = OfflineProvider()
        self.contexts = []
        self.order = []
        self.hook = hook

    def synthesize(self, question, evidence, context=None):
        self.contexts.append(context)
        self.order.append(question)
        if self.hook:
            self.hook()
        return self.real.synthesize(question, evidence, context)


@pytest.fixture
def spy(monkeypatch):
    provider = Spy()
    monkeypatch.setattr("app.chat.service.get_provider", lambda: provider)
    return provider


def _texts(answer: dict) -> list[str]:
    """Strings that only the answer itself carries (quoted document sentences)."""
    return [s for s in answer["key_points"] if len(s) > 30]


def _fee_answer(team, room="team", who="theo"):
    team.share("peter", "fin-fee-model")
    text = f"@Co-X {FEE_QUESTION}" if room == "team" else FEE_QUESTION
    answer = team.ask(who, room, text)
    assert answer["status"] == "done" and answer["body"] != NOTHING, answer
    return answer


# ---------------------------------------------------------------------------
# Un-share and re-share
# ---------------------------------------------------------------------------

def test_unshare_hides_the_answer_in_every_route_and_reshare_restores_it(team, spy):
    from app.chat.service import lineage

    answer = _fee_answer(team)
    assert "fin-fee-model" in lineage(answer["id"])
    quotes = _texts(answer)
    assert quotes
    pinned = team.c["rina"].post(f"/messages/{answer['id']}/pin", json={"kind": "fact"})
    assert pinned.status_code == 200
    before = team.thread("rina", "team")

    team.level("peter", "fin-fee-model", "private")

    for who in MEMBER_KEYS:
        thread = team.thread(who, "team")
        hidden = [m for m in thread["messages"] if m["id"] == answer["id"]][0]
        assert hidden["body"] == HIDDEN and hidden["hidden"] is True
        for key in ("context_used", "citations", "key_points", "risks", "action_items"):
            assert key not in hidden
        assert thread["pins"] == []
        dumped = json.dumps(thread)
        assert not any(q in dumped for q in quotes)
        assert thread["scope_key"] != before["scope_key"]

    # Hidden text can't be pinned again or shared.
    assert team.c["ishan"].post(f"/messages/{answer['id']}/pin",
                                json={"kind": "fact"}).status_code == 409

    # It can't feed later answers.
    later = team.ask("dalia", "team", "@Co-X Anything else on conversion?")
    context = spy.contexts[-1]
    assert all(m["text"] != answer["body"] for m in context["messages"])
    assert context["pins"] == []
    assert "fin-fee-model" not in lineage(later["id"])

    # Sharing again brings it back, pin included.
    team.share("peter", "fin-fee-model")
    restored = team.message("ishan", "team", answer["id"])
    assert restored["body"] == answer["body"] and restored["hidden"] is False
    assert [p["message_id"] for p in team.thread("ishan", "team")["pins"]] == [answer["id"]]


def test_a_persons_typed_text_stays_when_a_source_is_unshared(team, spy):
    answer = _fee_answer(team)
    quote = _texts(answer)[0]
    typed = team.post("rina", "team", f"Quoting Co-X: {quote}").json()["message"]

    team.level("peter", "fin-fee-model", "private")
    thread = team.thread("ishan", "team")
    bodies = {m["id"]: m["body"] for m in thread["messages"]}
    assert bodies[answer["id"]] == HIDDEN
    assert bodies[typed["id"]] == f"Quoting Co-X: {quote}"
    assert bodies[answer["reply_to"]] == f"@Co-X {FEE_QUESTION}"


def test_a_shared_personal_answer_hides_when_another_member_unshares(team, spy):
    from app.chat.service import lineage

    team.share("peter", "fin-fee-model")
    answer = team.ask("theo", "personal:theo",
                      "What did the fee model assume about conversion, "
                      "and what did the PRD assume about seller prices?")
    own = lineage(answer["id"])
    assert {"fin-fee-model", "prod-prd"} <= own   # Peter's team piece, Theo's private one

    shared = team.c["theo"].post(f"/messages/{answer['id']}/share")
    assert shared.status_code == 200, shared.text
    message = shared.json()["message"]
    # Posting is consent for Theo's own collections only.
    assert lineage(message["id"]) == {c for c in own if not c.startswith("prod-")}
    assert team.message("rina", "team", message["id"])["body"] == answer["body"]

    team.level("peter", "fin-fee-model", "private")
    for who in MEMBER_KEYS:
        assert team.message(who, "team", message["id"])["body"] == HIDDEN
    assert team.message("theo", "personal:theo", answer["id"])["body"] == HIDDEN
    assert team.c["theo"].post(f"/messages/{answer['id']}/share").status_code == 409

    team.share("peter", "fin-fee-model")
    assert team.message("dalia", "team", message["id"])["body"] == answer["body"]


# ---------------------------------------------------------------------------
# Review Focus 1: a level or the day changes while Co-X is writing
# ---------------------------------------------------------------------------

def _change_during_answer(monkeypatch, change):
    provider = Spy(hook=change)
    monkeypatch.setattr("app.chat.service.get_provider", lambda: provider)
    return provider


def test_a_level_change_during_the_answer_discards_it(team, monkeypatch):
    from app.chat import service
    from app.store import repo
    from app.store.db import app_engine

    _change_during_answer(
        monkeypatch, lambda: repo.set_level(app_engine(), "fin-fee-model", "team"))
    reply = team.post("theo", "team", f"@Co-X {FEE_QUESTION}").json()["reply"]
    team.wait()

    card = team.message("rina", "team", reply["id"])
    assert card["status"] == "discarded" and card["body"] == service.DISCARDED_TEXT
    assert card["can_retry"] is True
    assert service.lineage(reply["id"]) == set()


def test_a_day_change_during_the_answer_discards_it(team, monkeypatch):
    from app.chat import service
    from app.store import repo
    from app.store.db import app_engine

    _change_during_answer(monkeypatch, lambda: repo.set_day(app_engine(), 14))
    reply = team.post("theo", "team", f"@Co-X {FEE_QUESTION}").json()["reply"]
    team.wait()

    card = team.message("rina", "team", reply["id"])
    assert card["status"] == "discarded" and card["body"] == service.DISCARDED_TEXT


def test_an_unrelated_change_in_another_room_does_not_discard(team, monkeypatch):
    from app.store import repo
    from app.store.db import app_engine

    # Theo's private notes going off changes nothing the team room can read.
    _change_during_answer(
        monkeypatch, lambda: repo.set_level(app_engine(), "prod-private", "off"))
    reply = team.post("theo", "team", f"@Co-X {FEE_QUESTION}").json()["reply"]
    team.wait()
    assert team.message("rina", "team", reply["id"])["status"] == "done"


# ---------------------------------------------------------------------------
# Review Focus 2: the story day moves back, then forward
# ---------------------------------------------------------------------------

def test_moving_the_day_back_hides_later_messages_and_pins(team, spy):
    typed = team.post("rina", "team", "Completion fell hard today.").json()["message"]
    answer = team.ask("theo", "team", "@Co-X What is checkout completion today?")
    team.c["ishan"].post(f"/messages/{typed['id']}/pin", json={"kind": "fact"})

    team.day(12)
    thread = team.thread("dalia", "team")
    # The day change itself leaves a system line; nothing a person or Co-X wrote shows.
    assert [m for m in thread["messages"] if m["kind"] != "system"] == [] and thread["pins"] == []
    assert "Completion fell hard today." not in json.dumps(thread)

    # Nor do they feed an answer given on day 12.
    early = team.ask("dalia", "team", "@Co-X What is checkout completion?")
    assert spy.contexts[-1]["messages"] == [] and spy.contexts[-1]["pins"] == []

    team.day(13)
    ids = [m["id"] for m in team.thread("dalia", "team")["messages"]]
    assert {typed["id"], answer["id"], early["id"]} <= set(ids)
    assert [p["message_id"] for p in team.thread("dalia", "team")["pins"]] == [typed["id"]]


# ---------------------------------------------------------------------------
# Review Focus 4: two people ask at the same second
# ---------------------------------------------------------------------------

def test_two_simultaneous_team_questions_both_finish_in_posting_order(team, monkeypatch):
    provider = Spy(hook=lambda: time.sleep(0.05))
    monkeypatch.setattr("app.chat.service.get_provider", lambda: provider)
    gate = threading.Barrier(2)

    def ask(who):
        gate.wait()
        r = team.post(who, "team", f"@Co-X {who} asks: what is checkout completion?")
        assert r.status_code == 200, r.text
        return r.json()["reply"]["id"]

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(ask, ["rina", "ishan"]))
    team.wait()

    by_id = sorted(replies)
    done = [team.message("peter", "team", rid) for rid in by_id]
    assert [m["status"] for m in done] == ["done", "done"]
    # The worker answered them in posting order.
    posted = [m for m in team.thread("peter", "team")["messages"] if m["author"] != "cox"]
    first_asker = posted[0]["author"]
    assert provider.order[0].startswith(f"{first_asker} asks")


# ---------------------------------------------------------------------------
# Review Focus 5: a restart leaves a pending answer behind
# ---------------------------------------------------------------------------

def test_a_pending_answer_at_startup_becomes_an_error_with_retry(team, spy):
    from app.chat import service
    from app.main import app
    from app.store import schema as t
    from app.store.db import app_engine

    with app_engine().begin() as conn:
        stuck = conn.execute(t.messages.insert().values(
            room="team", author="cox", kind="cox", body="Co-X is thinking",
            status="pending", day=13, asker="theo", question=FEE_QUESTION)).inserted_primary_key[0]

    with TestClient(app) as restarted:       # startup runs recover_pending()
        sign_in(restarted, "theo")
        card = [m for m in restarted.get("/rooms/team/messages").json()["messages"]
                if m["id"] == stuck][0]
        assert card["status"] == "error" and card["can_retry"] is True
        assert card["body"] == service.RESTART_TEXT

        retried = restarted.post(f"/messages/{stuck}/retry")
        assert retried.status_code == 200, retried.text
        team.wait()
        done = [m for m in restarted.get("/rooms/team/messages").json()["messages"]
                if m["id"] == stuck][0]
        assert done["status"] == "done"


def test_pinning_again_after_the_day_moves_back_brings_the_pin_to_today(team, spy):
    team.day(12)
    typed = team.post("rina", "team", "We pause half of buyers.").json()["message"]
    team.day(13)
    team.c["ishan"].post(f"/messages/{typed['id']}/pin", json={"kind": "fact"})
    team.day(12)
    assert team.thread("dalia", "team")["pins"] == []      # the pin is from day 13

    again = team.c["dalia"].post(f"/messages/{typed['id']}/pin", json={"kind": "decision"})
    assert again.status_code == 200, again.text
    pins = team.thread("dalia", "team")["pins"]
    assert [(p["message_id"], p["kind"], p["day"]) for p in pins] == [(typed["id"], "decision", 12)]


# ---------------------------------------------------------------------------
# The story-day system line is not content
# ---------------------------------------------------------------------------

def _system_line(team):
    team.day(13)
    return next(m for m in team.thread("rina", "team")["messages"] if m["kind"] == "system")


def test_a_system_line_cannot_be_pinned(team):
    line = _system_line(team)
    r = team.c["theo"].post(f"/messages/{line['id']}/pin", json={"kind": "fact"})
    assert r.status_code == 409
    assert team.thread("theo", "team")["pins"] == []


def test_a_system_line_never_reaches_the_answer_context(team, spy):
    _system_line(team)
    team.ask("theo", "team", "@Co-X What is checkout completion today?")
    context = spy.contexts[-1]
    assert "Story day set" not in json.dumps(context)
    assert context["messages"] == [] and context["pins"] == []


def test_message_and_activity_times_carry_a_utc_offset(team):
    from datetime import datetime
    line = _system_line(team)
    assert datetime.fromisoformat(line["created_at"]).utcoffset() is not None
    team.share("peter", "fin-fee-model")
    entries = team.c["peter"].get("/activity").json()["activity"]
    assert entries and all(datetime.fromisoformat(e["created_at"]).utcoffset() is not None for e in entries)
