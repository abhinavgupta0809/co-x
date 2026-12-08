"""Build the shipped index: python tools/build_prebuilt.py offline|openai [--sqlite]

Writes prebuilt/<provider>/chunks.jsonl from demo_data/refoldly. The openai
build uses OpenAI embeddings (text-embedding-3-small) and the OFFLINE rules for
every chunk's graph extraction, so it makes no language-model call (about $0.05).
It still keeps the cost guard: it prints the token totals, stops if the
projected cost is above MAX_COST, and stops launching calls once actual spend
reaches it. It reads the key
from the environment (app.config loads .env) and never prints it.

--sqlite also writes prebuilt/refoldly.sqlite (from demo_data/refoldly/load_sqlite.py).
"""

import argparse
import importlib.util
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ingestion.prebuilt import build_prebuilt, unique_chunks  # noqa: E402

DATA = ROOT / "demo_data" / "refoldly"
MAX_COST = 3.00
# ASSUMPTION: no published price for gpt-6-luna is in this repo. These are
# deliberately high placeholder rates (USD per million tokens), so the guard
# errs toward stopping. text-embedding-3-small is $0.02 per million.
PRICE_IN, PRICE_OUT, PRICE_EMBED = 5.00, 20.00, 0.02  # in/out only matter if an LLM step is added


class Usage:
    def __init__(self):
        self.lock = threading.Lock()
        self.input = self.output = self.embed = 0

    def cost(self) -> float:
        return (self.input * PRICE_IN + self.output * PRICE_OUT + self.embed * PRICE_EMBED) / 1e6


def tracking_provider(usage: Usage):
    """The OpenAI provider, counting embedding tokens. Used for embeddings only."""
    from app.providers.openai_provider import OpenAIProvider, EMBEDDING_MODEL, get_client

    class Tracking(OpenAIProvider):
        def embed(self, texts):
            response = get_client().embeddings.create(model=EMBEDDING_MODEL, input=texts)
            with usage.lock:
                usage.embed += response.usage.total_tokens
            return [item.embedding for item in response.data]

        def extract_graph(self, chunk):
            raise AssertionError("the openai build never calls the language model")

    return Tracking()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=["offline", "openai"])
    parser.add_argument("--sqlite", action="store_true")
    args = parser.parse_args()

    out = ROOT / "prebuilt" / args.provider / "chunks.jsonl"

    if args.sqlite:
        spec = importlib.util.spec_from_file_location("load_sqlite", DATA / "load_sqlite.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        print("Wrote", module.load(ROOT / "prebuilt" / "refoldly.sqlite"))

    if args.provider == "offline":
        print(build_prebuilt("offline", DATA, out))
        return 0

    usage = Usage()

    def checkpoint(done: int, remaining: int):
        # Only live (uncached) extractions have cost anything, so project from those.
        embed_cost = usage.embed * PRICE_EMBED / 1e6
        per_chunk = (usage.cost() - embed_cost) / done if done else 0.0
        projected = usage.cost() + per_chunk * remaining
        print(f"after {done} live extractions: input {usage.input} tok, output {usage.output} tok, "
              f"embed {usage.embed} tok, spent ${usage.cost():.4f}, {remaining} live left, "
              f"projected total ${projected:.2f}", flush=True)
        if projected > MAX_COST:
            raise SystemExit(f"STOP: projected ${projected:.2f} is above ${MAX_COST:.2f}")

    print(f"{len(unique_chunks(DATA))} unique chunks to build")
    from app.providers.offline_provider import OfflineProvider

    summary = build_prebuilt("openai", DATA, out, provider=tracking_provider(usage),
                             extract_provider=OfflineProvider(), checkpoint=checkpoint,
                             within_budget=lambda: usage.cost() < MAX_COST)
    print(summary)
    print(f"TOTAL input {usage.input} tok, output {usage.output} tok, embed {usage.embed} tok, "
          f"estimated ${usage.cost():.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
