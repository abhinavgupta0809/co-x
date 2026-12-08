"""The prebuilt index: build once (offline here), ship as JSONL, load with no model calls."""

import json
import sqlite3

import pytest

from conftest import DEMO_DATA


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from app.ingestion.prebuilt import build_prebuilt

    out = tmp_path_factory.mktemp("prebuilt") / "chunks.jsonl"
    summary = build_prebuilt("offline", DEMO_DATA, out)
    return {"out": out, "summary": summary}


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_building_twice_gives_identical_bytes(built, tmp_path):
    from app.ingestion.prebuilt import build_prebuilt

    again = tmp_path / "again.jsonl"
    build_prebuilt("offline", DEMO_DATA, again)

    assert again.read_bytes() == built["out"].read_bytes()


def test_each_line_has_the_agreed_fields_and_rounded_floats(built):
    lines = _lines(built["out"])

    assert len(lines) == built["summary"]["chunks"] >= 190
    first = lines[0]
    assert set(first) == {"id", "text", "source", "source_type", "author", "timestamp",
                          "metadata", "embedding", "extraction"}
    assert first["metadata"]["collection_id"] and isinstance(first["metadata"]["day"], int)
    assert all(round(x, 6) == x for x in first["embedding"])
    assert set(first["extraction"]) == {"entities", "relationships"}


def _no_embed(monkeypatch):
    from app.providers import get_provider

    def boom(*args, **kwargs):
        raise AssertionError("embed was called")

    monkeypatch.setattr(get_provider(), "embed", boom)


def _store_ids():
    from app.retrieval import keyword_search, vector_store

    chroma = set(vector_store.get_collection().get(include=[])["ids"])
    with sqlite3.connect(keyword_search.db_path()) as con:
        fts = [r[0] for r in con.execute("SELECT id FROM chunks_fts")]
    return chroma, fts


def test_loading_calls_no_model_and_matches_the_line_count(built, offline_env, monkeypatch):
    from app.ingestion.prebuilt import load_prebuilt

    _no_embed(monkeypatch)
    count = load_prebuilt("offline", built["out"])

    chroma, fts = _store_ids()
    assert count == len(_lines(built["out"])) == len(chroma) == len(fts)


def test_loading_twice_does_not_duplicate_either_store(built, offline_env):
    from app.ingestion.prebuilt import load_prebuilt

    load_prebuilt("offline", built["out"])
    load_prebuilt("offline", built["out"])

    chroma, fts = _store_ids()
    assert len(chroma) == len(fts) == len(set(fts)) == len(_lines(built["out"]))
    assert chroma == set(fts)


def test_loading_leaves_chroma_and_fts_holding_the_same_chunks_after_other_data(built, offline_env):
    """Orion chunks indexed earlier must not linger in Chroma while FTS is rebuilt."""
    from app.ingestion.pipeline import initialize_sample_data
    from app.ingestion.prebuilt import load_prebuilt

    initialize_sample_data()
    load_prebuilt("offline", built["out"])

    chroma, fts = _store_ids()
    assert chroma == set(fts)
    assert not any(i.startswith("orion") or "_chunk_" not in i for i in chroma)


def test_the_lines_extraction_wins_over_a_stale_cached_one(built, offline_env):
    from app.graph.models import Entity, GraphExtraction
    from app.graph.storage import load_extraction, save_extraction
    from app.ingestion.prebuilt import load_prebuilt

    line = _lines(built["out"])[0]
    save_extraction(GraphExtraction(entities=[Entity(name="STALE", entity_type="Person")]), line["id"])

    load_prebuilt("offline", built["out"])

    assert load_extraction(line["id"]).model_dump() == line["extraction"]


def test_loading_clears_the_graph_cache(built, offline_env):
    from app.access.scope import Scope
    from app.ingestion.prebuilt import load_prebuilt
    from app.retrieval.scoped import scoped_graph

    scope = Scope(frozenset({_lines(built["out"])[0]["metadata"]["collection_id"]}), 30)
    assert scoped_graph(scope).number_of_nodes() == 0  # nothing loaded yet, now cached

    load_prebuilt("offline", built["out"])

    assert scoped_graph(scope).number_of_nodes() > 0


def test_the_store_boots_without_a_key_and_loads_the_shipped_file(built, offline_env, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    shipped = built["out"].parent / "offline"
    shipped.mkdir()
    (shipped / "chunks.jsonl").write_bytes(built["out"].read_bytes())
    monkeypatch.setenv("COX_PREBUILT", str(built["out"].parent))
    _no_embed(monkeypatch)

    from app.main import app

    with TestClient(app):
        chroma, fts = _store_ids()
        assert len(chroma) == len(fts) == len(_lines(built["out"]))


def test_ensure_prebuilt_skips_the_reload_when_the_file_is_unchanged(built, offline_env, monkeypatch):
    from app.ingestion import prebuilt

    shipped = built["out"].parent / "offline"
    shipped.mkdir(exist_ok=True)
    (shipped / "chunks.jsonl").write_bytes(built["out"].read_bytes())
    monkeypatch.setenv("COX_PREBUILT", str(built["out"].parent))

    assert prebuilt.ensure_prebuilt() == len(_lines(built["out"]))
    assert prebuilt.ensure_prebuilt() is None            # already current

    (shipped / "chunks.jsonl").write_bytes(built["out"].read_bytes() + b"\n")
    assert prebuilt.ensure_prebuilt() is not None         # file changed: reload


def test_ensure_prebuilt_does_nothing_without_a_file(offline_env, monkeypatch, tmp_path):
    from app.ingestion import prebuilt

    monkeypatch.setenv("COX_PREBUILT", str(tmp_path / "none"))
    assert prebuilt.ensure_prebuilt() is None


@pytest.mark.parametrize("message,expected_empty", [
    ("database is locked", True),
    ("database table is locked", True),
    ("database is busy", True),
])
def test_keyword_search_reads_a_locked_database_as_empty(offline_env, monkeypatch, message, expected_empty):
    from app.access.scope import Scope
    from app.ingestion.pipeline import index_documents
    from app.ingestion.models import Document
    from app.retrieval import keyword_search as ks

    index_documents([Document(id="d", source="s", source_type="note", text="payout fee",
                              metadata={"collection_id": "c", "day": 1})])

    class Locked:
        def execute(self, *a, **k):
            raise sqlite3.OperationalError(message)

        def close(self):
            pass

    monkeypatch.setattr(ks, "get_connection", lambda: Locked())
    assert ks.keyword_search("payout", Scope(frozenset({"c"}), 9)) == []


def test_keyword_search_still_raises_other_operational_errors(offline_env, monkeypatch):
    from app.access.scope import Scope
    from app.ingestion.pipeline import index_documents
    from app.ingestion.models import Document
    from app.retrieval import keyword_search as ks

    index_documents([Document(id="d", source="s", source_type="note", text="payout fee",
                              metadata={"collection_id": "c", "day": 1})])

    class Broken:
        def execute(self, *a, **k):
            raise sqlite3.OperationalError("fts5: syntax error near x")

        def close(self):
            pass

    monkeypatch.setattr(ks, "get_connection", lambda: Broken())
    with pytest.raises(sqlite3.OperationalError):
        ks.keyword_search("payout", Scope(frozenset({"c"}), 9))


# ---- cost guard: live calls only ----

class CountingProvider:
    """Offline rules, but counts live extractions and 'spends' one unit each."""

    def __init__(self):
        from app.providers.offline_provider import OfflineProvider
        import threading

        self._inner = OfflineProvider()
        self.name, self.model = "offline", "counting"
        self.live = 0
        self._lock = threading.Lock()

    def embed(self, texts):
        return self._inner.embed(texts)

    def extract_graph(self, chunk):
        with self._lock:
            self.live += 1
        return self._inner.extract_graph(chunk)


def _filled_cache(tmp_path):
    from app.ingestion.prebuilt import build_prebuilt, unique_chunks

    cache = tmp_path / "cache"
    build_prebuilt("offline", DEMO_DATA, tmp_path / "a.jsonl", provider=CountingProvider(), cache_dir=cache)
    return cache, [c.id for c in unique_chunks(DEMO_DATA)]


def test_a_fully_cached_run_makes_no_live_calls_and_reports_none(tmp_path):
    from app.ingestion.prebuilt import build_prebuilt

    cache, ids = _filled_cache(tmp_path)
    provider, seen = CountingProvider(), []
    build_prebuilt("offline", DEMO_DATA, tmp_path / "b.jsonl", provider=provider, cache_dir=cache,
                   checkpoint=lambda done, remaining: seen.append((done, remaining)))

    assert provider.live == 0 and seen == [(0, 0)]
    assert (tmp_path / "b.jsonl").read_bytes() == (tmp_path / "a.jsonl").read_bytes()


def test_checkpoint_projects_from_uncached_chunks_not_the_first_ten_by_id(tmp_path):
    """First 10 ids cached: the old guard saw ~0 spend. Now the 10 live ones are measured."""
    from app.ingestion.prebuilt import build_prebuilt

    cache, ids = _filled_cache(tmp_path)
    for chunk_id in ids[10:]:
        (cache / f"{chunk_id}.json").unlink()

    provider, seen = CountingProvider(), []

    def checkpoint(done, remaining):
        seen.append((done, remaining, provider.live))

    build_prebuilt("offline", DEMO_DATA, tmp_path / "c.jsonl", provider=provider, cache_dir=cache,
                   checkpoint=checkpoint, workers=4)

    uncached = len(ids) - 10
    assert seen == [(10, uncached - 10, 10)]       # 10 live calls happened before the guard looked
    assert provider.live == uncached


def test_a_stale_cache_entry_is_not_used(tmp_path):
    from app.ingestion.prebuilt import build_prebuilt

    cache, ids = _filled_cache(tmp_path)
    entry = json.loads((cache / f"{ids[0]}.json").read_text())
    entry["text_sha256"] = "0" * 64
    (cache / f"{ids[0]}.json").write_text(json.dumps(entry))

    provider = CountingProvider()
    build_prebuilt("offline", DEMO_DATA, tmp_path / "d.jsonl", provider=provider, cache_dir=cache)
    assert provider.live == 1


def test_the_running_cap_stops_new_live_calls(tmp_path):
    from app.ingestion.prebuilt import build_prebuilt

    provider = CountingProvider()

    with pytest.raises(RuntimeError, match="budget"):
        build_prebuilt("offline", DEMO_DATA, tmp_path / "e.jsonl", provider=provider, workers=8,
                       cache_dir=tmp_path / "cache", within_budget=lambda: provider.live < 25)

    assert 25 <= provider.live < 25 + 8     # in-flight calls may finish, no new ones start
    assert not (tmp_path / "e.jsonl").exists()


# ---- stores stay identical after any load / ingest sequence ----

def _shipped(built, monkeypatch):
    shipped = built["out"].parent / "offline"
    shipped.mkdir(exist_ok=True)
    (shipped / "chunks.jsonl").write_bytes(built["out"].read_bytes())
    monkeypatch.setenv("COX_PREBUILT", str(built["out"].parent))


def test_stores_match_after_load_then_ingest_then_reboot(built, offline_env, monkeypatch):
    from app.ingestion import prebuilt
    from app.ingestion.pipeline import initialize_sample_data

    _shipped(built, monkeypatch)
    prebuilt.ensure_prebuilt()
    initialize_sample_data()                         # POST /ingest/sample-data

    chroma, fts = _store_ids()
    assert chroma == set(fts) and len(fts) == len(set(fts))

    prebuilt.ensure_prebuilt()                       # next boot
    chroma, fts = _store_ids()
    assert chroma == set(fts) and len(fts) == len(set(fts))


def test_boot_reloads_when_the_stores_disagree(built, offline_env, monkeypatch):
    """Defense in depth: even if something left FTS short, the next boot repairs it."""
    from app.ingestion import prebuilt
    from app.retrieval import keyword_search

    _shipped(built, monkeypatch)
    prebuilt.ensure_prebuilt()
    with sqlite3.connect(keyword_search.db_path()) as con:
        con.execute("DELETE FROM chunks_fts WHERE rowid % 2 = 0")

    assert prebuilt.ensure_prebuilt() == len(_lines(built["out"]))
    chroma, fts = _store_ids()
    assert chroma == set(fts)


def test_a_sample_ingest_does_not_stop_the_next_boot_restoring_the_prebuilt(built, offline_env, monkeypatch):
    from app.ingestion import prebuilt
    from app.ingestion.pipeline import initialize_sample_data

    _shipped(built, monkeypatch)
    prebuilt.ensure_prebuilt()
    initialize_sample_data()
    chroma, _ = _store_ids()
    assert not any(i.startswith("refoldly") for i in chroma) or len(chroma) < len(_lines(built["out"]))

    assert prebuilt.ensure_prebuilt() == len(_lines(built["out"]))   # reboot: prebuilt is back
    chroma, fts = _store_ids()
    assert chroma == set(fts) == {line["id"] for line in _lines(built["out"])}


# ---- OpenAI-style build: embeddings from one provider, extractions from the offline rules ----

class FakeEmbedder:
    name, model = "openai", "fake-embedder"

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        return [[0.1234567891, 0.5] + [0.0] * 1534 for _ in texts]

    def extract_graph(self, chunk):
        raise AssertionError("a language model was asked to extract")


def test_embeddings_and_extractions_can_come_from_different_providers(built, tmp_path):
    from app.ingestion.prebuilt import _provider, build_prebuilt

    embedder = FakeEmbedder()
    out = tmp_path / "o.jsonl"
    build_prebuilt("openai", DEMO_DATA, out, provider=embedder, extract_provider=_provider("offline"))

    mine, offline = _lines(out), _lines(built["out"])
    assert len(mine) == len(offline)
    assert all(len(l["embedding"]) == 1536 and l["embedding"][0] == 0.123457 for l in mine)
    assert [l["extraction"] for l in mine] == [l["extraction"] for l in offline]


def test_the_budget_also_stops_embedding(tmp_path):
    from app.ingestion.prebuilt import _provider, build_prebuilt

    embedder = FakeEmbedder()
    with pytest.raises(RuntimeError, match="budget"):
        build_prebuilt("openai", DEMO_DATA, tmp_path / "x.jsonl", provider=embedder,
                       extract_provider=_provider("offline"), within_budget=lambda: embedder.calls < 1)
    assert embedder.calls == 1
