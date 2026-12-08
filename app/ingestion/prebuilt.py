"""The prebuilt index: chunks, embeddings and graph extractions as one JSONL file.

The hosted server must boot without a model call, so the demo dataset is
chunked, embedded and extracted once (tools/build_prebuilt.py) and shipped as
prebuilt/<provider>/chunks.jsonl. At startup the file is loaded into Chroma,
the keyword index and the extraction cache.

One line per chunk: {id, text, source, source_type, author, timestamp,
metadata, embedding, extraction}. Floats are rounded to 6 places and lines are
sorted by chunk id, so building twice gives identical bytes.
"""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.config import prebuilt_stamp_path, provider_name
from app.graph.models import GraphExtraction
from app.graph.storage import save_extraction
from app.ingestion.models import Document
from app.ingestion.pipeline import _check_access_metadata
from app.ingestion.refoldly_loader import load_refoldly
from app.processing.chunking import chunk_documents
from app.processing.deduplication import detect_duplicates
from app.retrieval import vector_store
from app.retrieval import keyword_search
from app.retrieval.keyword_search import build_keyword_index
from app.retrieval.scoped import clear_graph_cache

PRECISION = 6
EMBED_BATCH = 64
FIRST_BATCH = 10          # extracted one by one, then checkpoint() may stop the build
RETRIES = 3


def prebuilt_dir() -> Path | None:
    """Where shipped indexes live: COX_PREBUILT, else ./prebuilt. Empty disables."""
    value = os.getenv("COX_PREBUILT")

    if value is None:
        return Path("prebuilt")

    return Path(value) if value.strip() else None


def prebuilt_path(provider: str | None = None) -> Path | None:
    base = prebuilt_dir()
    return base / (provider or provider_name()) / "chunks.jsonl" if base else None


def _provider(name: str):
    # Built directly (not through get_provider) so the build never depends on
    # COX_PROVIDER or the storage folder.
    if name == "offline":
        from app.providers.offline_provider import OfflineProvider
        return OfflineProvider()

    if name == "openai":
        from app.providers.openai_provider import OpenAIProvider
        return OpenAIProvider()

    raise ValueError(f"unknown provider {name!r}")


def _round(values: list[float]) -> list[float]:
    return [round(float(v), PRECISION) for v in values]


def _cache_file(chunk: Document, cache_dir: Path | None) -> Path | None:
    return cache_dir / f"{chunk.id}.json" if cache_dir else None


def _cached_extraction(chunk: Document, cache_dir: Path | None) -> GraphExtraction | None:
    """A cached extraction, only if it was made from this exact chunk text."""
    path = _cache_file(chunk, cache_dir)

    if path is None or not path.exists():
        return None

    entry = json.loads(path.read_text(encoding="utf-8"))
    text_hash = hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()

    if entry.get("text_sha256") != text_hash:
        return None

    return GraphExtraction.model_validate(entry["extraction"])


def _live_extraction(provider, chunk: Document, cache_dir: Path | None, within_budget) -> GraphExtraction:
    last_error = None

    for _ in range(RETRIES):
        # Checked before every live call, retries included, so spend can't run on.
        if within_budget is not None and not within_budget():
            raise RuntimeError(f"budget reached before extracting {chunk.id}")
        try:
            extraction = provider.extract_graph(chunk)
            break
        except Exception as error:  # network, rate limit, bad JSON: try again
            last_error = error
    else:
        raise RuntimeError(f"extraction failed for {chunk.id} after {RETRIES} tries") from last_error

    path = _cache_file(chunk, cache_dir)

    if path:
        cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "text_sha256": hashlib.sha256(chunk.text.encode("utf-8")).hexdigest(),
            "extraction": extraction.model_dump(),
        }), encoding="utf-8")

    return extraction


def unique_chunks(data_dir: Path) -> list[Document]:
    documents = load_refoldly(data_dir)
    _check_access_metadata(documents)
    chunks = detect_duplicates(chunk_documents(documents))
    return sorted((c for c in chunks if not c.metadata["is_duplicate"]), key=lambda c: c.id)


def build_prebuilt(provider_name: str, data_dir: Path, out: Path, *, provider=None,
                   workers: int = 1, cache_dir: Path | None = None, checkpoint=None,
                   within_budget=None, extract_provider=None) -> dict:
    """Chunk the dataset, embed and extract every unique chunk, write `out`.

    `provider` replaces the named one (the OpenAI build passes a usage-tracking
    subclass) and makes the embeddings. `extract_provider` (default: the same
    provider) makes the graph extractions: the OpenAI build uses the offline
    rules here, so it makes no language-model call. Cached extractions cost nothing. The first FIRST_BATCH chunks
    that need a LIVE call run one by one, then `checkpoint(live_done,
    live_remaining)` runs and may raise to stop before the rest is spent.
    `within_budget()` is checked before every live call (retries included);
    once it returns False the build raises. Returns {"chunks", "provider", "path"}.
    """

    provider = provider or _provider(provider_name)
    extractor = extract_provider or provider
    chunks = unique_chunks(Path(data_dir))

    embeddings: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH):
        if within_budget is not None and not within_budget():
            raise RuntimeError("budget reached before embedding")
        batch = chunks[start:start + EMBED_BATCH]
        embeddings.extend(provider.embed([c.text for c in batch]))

    extractions: dict[str, GraphExtraction] = {}
    todo: list[Document] = []

    for chunk in chunks:
        cached = _cached_extraction(chunk, cache_dir)
        if cached is None:
            todo.append(chunk)
        else:
            extractions[chunk.id] = cached

    def extract(chunk):
        return chunk.id, _live_extraction(extractor, chunk, cache_dir, within_budget)

    head, rest = todo[:FIRST_BATCH], todo[FIRST_BATCH:]

    for chunk in head:
        extractions.update([extract(chunk)])

    if checkpoint:
        checkpoint(len(head), len(rest))

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            extractions.update(pool.map(extract, rest))
    else:
        extractions.update(extract(c) for c in rest)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    with out.open("w", encoding="utf-8", newline="\n") as file:
        for chunk, embedding in zip(chunks, embeddings):
            line = {
                "id": chunk.id,
                "text": chunk.text,
                "source": chunk.source,
                "source_type": chunk.source_type,
                "author": chunk.author,
                "timestamp": chunk.timestamp,
                "metadata": chunk.metadata,
                "embedding": _round(embedding),
                "extraction": extractions[chunk.id].model_dump(),
            }
            file.write(json.dumps(line, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")

    return {"chunks": len(chunks), "provider": provider_name, "path": str(out)}


def _read(src: Path):
    with Path(src).open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                yield json.loads(line)


def load_prebuilt(provider_name: str, src: Path) -> int:
    """Load a prebuilt file into the stores with no model call. Returns the chunk count.

    REPLACES the whole index: the vector collection is emptied and the keyword
    index rebuilt (build_keyword_index drops its table), so Chroma and the
    keyword index end up holding exactly the file's chunks, and loading twice
    gives the same result. Each line's own extraction is saved over any cached
    one for the same id, and the per-scope graph cache is cleared.
    """

    del provider_name  # the file already belongs to one provider; storage_root() follows the active one

    records = list(_read(src))
    chunks = [
        Document(id=r["id"], source=r["source"], source_type=r["source_type"], text=r["text"],
                 timestamp=r["timestamp"], author=r["author"], metadata=r["metadata"])
        for r in records
    ]
    _check_access_metadata(chunks)

    vector_store.reset_collection()
    vector_store.save_documents(chunks, [r["embedding"] for r in records])
    build_keyword_index(chunks)

    for record in records:
        save_extraction(GraphExtraction.model_validate(record["extraction"]), record["id"])

    clear_graph_cache()
    return len(chunks)


def _fingerprint(src: Path) -> str:
    digest = hashlib.sha256()
    with Path(src).open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_prebuilt() -> int | None:
    """Startup load. Loads the active provider's shipped file when the store is
    empty or was loaded from a different file; returns the count, or None when
    there was nothing to do. Later boots only hash the file."""

    src = prebuilt_path()

    if src is None or not src.exists():
        return None

    stamp = prebuilt_stamp_path()
    fingerprint = _fingerprint(src)
    stored = stamp.read_text().strip() if stamp.exists() else None

    if stored == fingerprint and vector_store.db_path().exists() \
            and vector_store.get_collection().count() > 0 \
            and vector_store.get_collection().count() == keyword_search.row_count():
        return None

    count = load_prebuilt(provider_name(), src)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(fingerprint)
    return count
