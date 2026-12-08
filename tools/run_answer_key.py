"""Measure chat against the answer key (demo_data/refoldly/answer_key.json).

For each of the 15 questions, on a fresh state: share the collections in
`share_first`, set the story day, ask in the question's room through the same
path the app uses (post, queue, worker), then compare the documents the answer
cites with `must_cite`. A question passes when every `must_cite` item is cited.

Then one more ask: q-01 on day 13 with nothing shared, in the team room. The
answer may show the numbers but must not state the late fee screen.

Everything runs in a temp storage with its own SQLite state, so it never
touches ./storage or a hosted database. Offline is free and deterministic.
With --provider openai the key comes from the environment or .env (via the
app's own load_dotenv); at most --max-calls model calls are made.

    .venv/bin/python tools/run_answer_key.py                     # offline
    .venv/bin/python tools/run_answer_key.py --provider openai   # one measured run
    .venv/bin/python tools/run_answer_key.py --json out.json
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / "demo_data" / "refoldly" / "answer_key.json"
MODEL = "gpt-6-luna"
FEE_SCREEN = re.compile(r"last screen|final screen|payment sheet|\b4\.2\b|late fee|fee (?:first )?(?:shows|appears)",
                        re.IGNORECASE)


def _prepare_env(provider: str, storage: Path) -> None:
    # Set explicitly (not popped), so .env can't point the run at real state.
    os.environ["COX_PROVIDER"] = provider
    os.environ["COX_STORAGE"] = str(storage)
    os.environ["COX_DATABASE_URL"] = f"sqlite:///{storage / provider / 'state.db'}"
    os.environ["COX_PREBUILT"] = str(ROOT / "prebuilt")
    os.environ["COX_DEMO_DATA"] = str(ROOT / "demo_data" / "refoldly")
    os.environ["OPENAI_MODEL"] = MODEL
    (storage / provider).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))


class CallCap:
    """Wraps the provider: counts synthesize calls and refuses past the cap."""

    def __init__(self, real, cap: int):
        self.real, self.cap, self.calls = real, cap, 0
        self.raw = []    # what the provider returned, before chat applies its rules
        self.name, self.model = real.name, real.model

    def synthesize(self, question, evidence, context=None):
        if self.calls >= self.cap:
            raise RuntimeError("model call cap reached")
        self.calls += 1
        brief = self.real.synthesize(question, evidence, context)
        self.raw.append({"question": question, "covered": brief.get("covered"),
                         "cited": brief.get("cited_chunk_ids", []), "answer": brief.get("answer", ""),
                         "evidence": [e["chunk_id"] for e in evidence]})
        return brief


def _ask(viewer, room: str, question: str, timeout: float) -> dict:
    from app.chat import queue as chat_queue
    from app.chat import service
    from app.store.db import app_engine

    text = f"@Co-X {question}" if room == "team" else question
    started = time.monotonic()
    reply_id = service.post_message(viewer, room, text)["reply"]["id"]
    if not chat_queue.wait_idle(timeout):
        raise RuntimeError("the answer never finished")
    with app_engine().connect() as conn:
        row = service._row(conn, reply_id)
    payload = json.loads(row["payload"]) if row["payload"] else {}
    return {"id": reply_id, "status": row["status"], "body": row["body"], "payload": payload,
            "seconds": round(time.monotonic() - started, 1)}


def _doc_id(chunk_id: str) -> str:
    return chunk_id.split("_chunk_")[0]


def _fresh(engine, day: int, share: list[str]) -> None:
    from app.store import repo

    repo.reset(engine)
    for collection_id in share:
        repo.set_level(engine, collection_id, "team")
    repo.set_day(engine, day)


def run(provider: str, max_calls: int, storage: Path, only: list[str] | None = None) -> dict:
    _prepare_env(provider, storage)

    from app.access.session import Viewer
    from app.chat import service
    from app.ingestion.prebuilt import ensure_prebuilt
    from app.providers import get_provider
    from app.store import repo
    from app.store.db import app_engine

    ensure_prebuilt()
    engine = app_engine()
    capped = CallCap(get_provider(), max_calls)
    service.get_provider = lambda: capped
    timeout = service.answer_timeout() + 15

    members = {name: key for key, name, *_ in repo.MEMBERS}
    roles = {key: role for key, _, _, role in repo.MEMBERS}
    questions = json.loads(KEY_FILE.read_text())["questions"]

    # q-01 on day 13 with nothing shared, in the team room. Asked first, so a
    # small call budget always covers it.
    q01 = questions[0]
    _fresh(engine, 13, [])
    answer = _ask(Viewer("theo", "product", False), "team", q01["question"], timeout)
    q01_check = {"status": answer["status"], "body": answer["body"],
                 "covered": answer["payload"].get("covered"),
                 "fee_screen_terms": sorted({m.group(0).lower() for m in FEE_SCREEN.finditer(answer["body"])})}

    results = []
    for q in questions:
        if only and q["id"] not in only:
            continue
        member = members.get(q["member"] or "", "theo")
        room = "team" if q["room"] == "team" else f"personal:{member}"
        _fresh(engine, q["story_day"], q["share_first"])
        answer = _ask(Viewer(member, roles[member], False), room, q["question"], timeout)
        cited = sorted({_doc_id(c["id"]) for c in answer["payload"].get("citations", [])})
        missing = [d for d in q["must_cite"] if d not in cited]
        results.append({"id": q["id"], "day": q["story_day"], "room": room, "asker": member,
                        "citations": answer["payload"].get("citations", []),
                        "status": answer["status"], "covered": answer["payload"].get("covered"),
                        "passed": answer["status"] == "done" and not missing,
                        "cited": cited, "missing": missing, "seconds": answer["seconds"],
                        "body": answer["body"]})

    from app.providers import openai_provider

    return {
        "provider": provider,
        "model": capped.model,
        "score": sum(r["passed"] for r in results),
        "total": len(results),
        "results": results,
        "q01_nothing_shared": q01_check,
        "model_calls": capped.calls,
        "raw": capped.raw,
        "openai_usage": dict(openai_provider.usage_totals) if provider == "openai" else None,
        "storage": str(storage),
    }


def _print(report: dict) -> None:
    print(f"Provider {report['provider']} ({report['model']}), storage {report['storage']}")
    for r in report["results"]:
        mark = "PASS" if r["passed"] else "fail"
        extra = f" missing {', '.join(r['missing'])}" if r["missing"] else ""
        print(f"  {mark}  {r['id']}  day {r['day']:>2}  {r['room']:<15} {r['status']:<9} "
              f"covered={r['covered']}  {r['seconds']}s{extra}")
    print(f"Score: {report['score']} of {report['total']}")
    check = report["q01_nothing_shared"]
    terms = ", ".join(check["fee_screen_terms"]) or "none"
    print(f"q-01, day 13, nothing shared: status {check['status']}, covered={check['covered']}, "
          f"fee screen terms found: {terms}")
    print("  " + check["body"].replace("\n", "\n  "))
    print(f"Model calls: {report['model_calls']}")
    if report["openai_usage"]:
        print(f"OpenAI usage: {report['openai_usage']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=("offline", "openai"), default="offline")
    parser.add_argument("--max-calls", type=int, default=20)
    parser.add_argument("--json", metavar="PATH", help="also write the full report here")
    parser.add_argument("--questions", metavar="IDS",
                        help="comma-separated ids (e.g. rf-q-01,rf-q-06) to ask only those; "
                             "the q-01 nothing-shared check always runs first")
    args = parser.parse_args()

    storage = Path(tempfile.mkdtemp(prefix="cox-answer-key-")) / "storage"
    only = [q.strip() for q in args.questions.split(",")] if args.questions else None
    report = run(args.provider, args.max_calls, storage, only)
    _print(report)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
