"""Measure the stage question in stage order (spec 13, rows 4:30 to 6:30).

run_answer_key.py starts every question on a fresh state, so it never sees
what the demo does: one thread, one store, answers piling up. This runs the
real sequence once, through the same paths the app uses (post, queue, worker,
the level route's function):

  1. reset, story day 13, nothing shared
  2. Theo asks the stage question in the team room        (before)
  3. each person shares their clue collection
  4. Theo asks again                                       (after)
  5. Peter un-shares fin-fee-model; the after answer must read as hidden for all five
  6. Theo asks again                                       (re-ask, without Finance)
  7. Peter shares it again; the after answer must come back for all five

Three model calls per run. Everything runs in a temp storage with its own
SQLite state. With --provider openai the key comes from the app's own
load_dotenv and the index is prebuilt/openai; at most --max-calls model calls.

    .venv/bin/python tools/run_stage.py                         # offline
    .venv/bin/python tools/run_stage.py --provider openai       # one measured run
    .venv/bin/python tools/run_stage.py --json out.json
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_answer_key import FEE_SCREEN, KEY_FILE, CallCap, _ask, _prepare_env  # noqa: E402

CLUE = {"rina": "ceo-board", "theo": "prod-prd", "ishan": "tech-release-gap",
        "dalia": "mkt-campaign", "peter": "fin-fee-model"}
UNSHARED = "fin-fee-model"
ASKER = "theo"


class Metered(CallCap):
    """CallCap plus each call's own token counts (from the provider's running totals)."""

    def synthesize(self, question, evidence, context=None):
        from app.providers import openai_provider

        before = dict(openai_provider.usage_totals)
        brief = super().synthesize(question, evidence, context)
        after = openai_provider.usage_totals
        self.raw[-1]["tokens"] = {k: after[k] - before[k] for k in ("input_tokens", "output_tokens")}
        self.raw[-1]["context_messages"] = [m["text"][:80] for m in (context or {}).get("messages", [])]
        return brief


def _collection_of() -> dict[str, str]:
    manifest = json.loads((KEY_FILE.parent / "manifest.json").read_text())
    return {item["id"]: item["collection"] for item in manifest["items"]}


def _set_level(viewer, collection_id: str, level: str) -> None:
    from app.api.access import LevelBody, set_level

    set_level(collection_id, LevelBody(level=level), viewer)


def _seen_by_all(viewers: dict, message_id: int) -> dict[str, str]:
    from app.chat import service

    return {key: service._message_view(v, message_id)["body"] for key, v in viewers.items()}


def _answer(raw: dict | None, asked: dict, collection_of: dict) -> dict:
    payload = asked["payload"]
    citations = payload.get("citations", [])
    clue_cited = sorted({collection_of.get(c["id"].split("_chunk_")[0]) for c in citations}
                        & set(CLUE.values()))
    return {
        "id": asked["id"], "status": asked["status"], "body": asked["body"],
        "covered": payload.get("covered"), "raw_covered": (raw or {}).get("covered"),
        "raw_answer": (raw or {}).get("answer"), "raw_cited": (raw or {}).get("cited", []),
        "citations": [{"id": c["id"], "label": c["label"], "owner": c.get("owner")} for c in citations],
        "clue_collections_cited": clue_cited,
        "context_used": payload.get("context_used"),
        "evidence": (raw or {}).get("evidence", []),
        "context_messages": (raw or {}).get("context_messages", []),
        "tokens": (raw or {}).get("tokens"),
        "seconds": asked["seconds"],
        "fee_screen_terms": sorted({m.group(0).lower() for m in FEE_SCREEN.finditer(asked["body"])}),
    }


def run(provider: str, max_calls: int, storage: Path) -> dict:
    _prepare_env(provider, storage)

    from app.access.session import Viewer
    from app.chat import service
    from app.ingestion.prebuilt import ensure_prebuilt
    from app.providers import get_provider, openai_provider
    from app.store import repo
    from app.store.db import app_engine

    ensure_prebuilt()
    engine = app_engine()
    metered = Metered(get_provider(), max_calls)
    service.get_provider = lambda: metered
    timeout = service.answer_timeout() + 15
    question = json.loads(KEY_FILE.read_text())["questions"][0]["question"]
    collection_of = _collection_of()
    viewers = {key: Viewer(key, role, False) for key, _, _, role in repo.MEMBERS}

    def ask() -> dict:
        calls = metered.calls
        reply = _ask(viewers[ASKER], "team", question, timeout)
        return _answer(metered.raw[-1] if metered.calls > calls else None, reply, collection_of)

    repo.reset(engine)
    repo.set_day(engine, 13)

    before = ask()
    for owner, collection_id in CLUE.items():
        _set_level(viewers[owner], collection_id, "team")
    after = ask()

    _set_level(viewers["peter"], UNSHARED, "private")
    hidden_views = _seen_by_all(viewers, after["id"])
    reask = ask()
    reask_lineage = sorted(service.lineage(reask["id"]))

    _set_level(viewers["peter"], UNSHARED, "team")
    restored_views = _seen_by_all(viewers, after["id"])

    owners_cited = sorted({owner for owner, cid in CLUE.items() if cid in after["clue_collections_cited"]})
    used_owners = sorted(s["owner"] for s in (after["context_used"] or {}).get("sources", []))
    checks = {
        "before: not covered, the line, headline numbers, no fee-screen claim":
            before["covered"] is False and before["body"].endswith(service.NOTHING)
            and before["body"] != service.NOTHING and not before["fee_screen_terms"],
        "after: covered and cites at least 3 of the 5 clue collections":
            after["covered"] is True and len(after["clue_collections_cited"]) >= 3,
        "after: Context used lists every cited clue collection's owner":
            bool(owners_cited) and set(owners_cited) <= set(used_owners),
        "un-share hides the after answer for all five":
            all(body == service.HIDDEN for body in hidden_views.values()),
        "re-ask cites nothing from fin-fee-model and wasn't given it":
            UNSHARED not in reask["clue_collections_cited"] and UNSHARED not in reask_lineage,
        "re-share restores the after answer for all five":
            all(body == after["body"] for body in restored_views.values()),
    }

    return {
        "provider": provider, "model": metered.model, "question": question,
        "before": before, "after": after, "reask": reask,
        "hidden_views": hidden_views, "restored_views": restored_views,
        "reask_lineage": reask_lineage, "after_owners_cited": owners_cited,
        "after_context_used_owners": used_owners,
        "checks": checks, "passed": all(checks.values()),
        "model_calls": metered.calls,
        "openai_usage": dict(openai_provider.usage_totals) if provider == "openai" else None,
        "storage": str(storage),
    }


def _print_answer(name: str, a: dict) -> None:
    print(f"\n--- {name}: status {a['status']}, covered={a['covered']} (raw {a['raw_covered']}), "
          f"{a['seconds']}s, tokens {a['tokens']}")
    print("  " + a["body"].replace("\n", "\n  "))
    if a["raw_answer"] is not None and a["raw_answer"].strip() != a["body"].strip():
        print("  model's own answer (not shown in the app):")
        print("    " + a["raw_answer"].replace("\n", "\n    "))
        print(f"    model cited: {', '.join(a['raw_cited']) or 'none'}")
    print("  citations: " + ("; ".join(f"{c['id']} ({c['owner'] or '-'})" for c in a["citations"]) or "none"))
    print(f"  clue collections cited: {', '.join(a['clue_collections_cited']) or 'none'}")
    used = a["context_used"] or {}
    print("  context used: sources " + ", ".join(f"{s['name']} {s['count']}" for s in used.get("sources", []))
          + f"; pins {used.get('pins')}; messages {used.get('messages')}; data {used.get('data')}")
    print(f"  evidence given ({len(a['evidence'])}): {', '.join(a['evidence'])}")
    print(f"  thread given: {a['context_messages']}")


def _print(report: dict) -> None:
    print(f"Provider {report['provider']} ({report['model']}), storage {report['storage']}")
    print(f"Question: {report['question']}")
    _print_answer("4:30 before sharing", report["before"])
    _print_answer("5:15 after all five share", report["after"])
    print(f"\n6:30 Peter un-shares: the after answer reads {sorted(set(report['hidden_views'].values()))}")
    _print_answer("6:30 re-ask without Finance", report["reask"])
    print(f"  re-ask lineage: {report['reask_lineage']}")
    back = all(b == report["after"]["body"] for b in report["restored_views"].values())
    print(f"\nPeter re-shares: the after answer is back for all five: {back}")
    print("\nChecks:")
    for name, ok in report["checks"].items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print(f"Model calls: {report['model_calls']}")
    if report["openai_usage"]:
        print(f"OpenAI usage: {report['openai_usage']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=("offline", "openai"), default="offline")
    parser.add_argument("--max-calls", type=int, default=3)
    parser.add_argument("--json", metavar="PATH", help="also write the full report here")
    args = parser.parse_args()

    storage = Path(tempfile.mkdtemp(prefix="cox-stage-")) / "storage"
    report = run(args.provider, args.max_calls, storage)
    _print(report)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
