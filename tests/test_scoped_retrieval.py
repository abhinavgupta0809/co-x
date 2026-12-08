"""Retrieval limited to a Scope: filters run inside the queries, so hidden
chunks can't crowd out a visible one, and the graph is built only from
visible chunks. Plus who may call which route at all.
"""

import pytest

QUERY = "seller payout fee schedule refund timing"
VISIBLE_CHUNK = "visible-doc_chunk_0"
HIDDEN_COUNT = 50


def _doc(doc_id, collection, text, day=1):
    from app.ingestion.models import Document

    return Document(id=doc_id, source="note", source_type="project_document", text=text,
                    metadata={"collection_id": collection, "day": day, "filename": doc_id})


@pytest.fixture
def crowded(offline_env):
    """50 hidden chunks that match the query better than the one visible chunk."""
    from app.access.scope import Scope
    from app.ingestion.pipeline import index_documents

    hidden = [_doc(f"hidden-{i:02d}", "hidden",
                   f"Seller payout fee schedule refund timing, revision {i}.")
              for i in range(HIDDEN_COUNT)]
    visible = _doc("visible-doc", "visible",
                   "Seller payout notes from the warehouse team about pallets and forklifts.")
    index_documents(hidden + [visible])
    return {"both": Scope(frozenset({"hidden", "visible"}), 9),
            "visible": Scope(frozenset({"visible"}), 9)}


def _ids(results):
    return [r["id"] for r in results]


def test_the_hidden_chunks_really_are_closer(crowded):
    from app.retrieval.keyword_search import keyword_search
    from app.retrieval.search import semantic_search

    assert VISIBLE_CHUNK not in _ids(semantic_search(QUERY, crowded["both"], top_k=5))
    assert VISIBLE_CHUNK not in _ids(keyword_search(QUERY, crowded["both"], top_k=5))


def test_semantic_search_still_returns_the_one_visible_chunk(crowded):
    from app.retrieval.search import semantic_search

    assert _ids(semantic_search(QUERY, crowded["visible"], top_k=5)) == [VISIBLE_CHUNK]


def test_semantic_search_recovers_when_filtered_hnsw_misses(crowded, monkeypatch):
    """Chroma's filtered HNSW query can return nothing for a tiny visible set
    (about 1 in 10 fresh indexes here). Force that miss deterministically."""
    from app.retrieval import search

    real = search.get_collection()

    class MissingQuery:
        def __getattr__(self, name):
            return getattr(real, name)

        def query(self, **kwargs):
            return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(search, "get_collection", lambda: MissingQuery())

    found = search.semantic_search(QUERY, crowded["visible"], top_k=5)
    assert _ids(found) == [VISIBLE_CHUNK]
    assert found[0]["text"].startswith("Seller payout notes") and found[0]["distance"] >= 0

    both = search.semantic_search(QUERY, crowded["both"], top_k=5)
    assert len(both) == 5 and VISIBLE_CHUNK not in _ids(both)
    assert [r["distance"] for r in both] == sorted(r["distance"] for r in both)


def test_keyword_search_still_returns_the_one_visible_chunk(crowded):
    from app.retrieval.keyword_search import keyword_search

    assert _ids(keyword_search(QUERY, crowded["visible"], top_k=5)) == [VISIBLE_CHUNK]


def test_scoped_search_still_returns_the_one_visible_chunk(crowded):
    from app.retrieval.scoped import scoped_search

    assert _ids(scoped_search(QUERY, crowded["visible"])) == [VISIBLE_CHUNK]


def test_scoped_chunks_and_chunk_respect_the_scope(crowded):
    from app.retrieval.scoped import scoped_chunk, scoped_chunks

    assert _ids(scoped_chunks(crowded["visible"])) == [VISIBLE_CHUNK]
    assert len(scoped_chunks(crowded["both"])) == HIDDEN_COUNT + 1
    assert scoped_chunk("hidden-00_chunk_0", crowded["visible"]) is None
    assert scoped_chunk("hidden-00_chunk_0", crowded["both"])["id"] == "hidden-00_chunk_0"
    assert scoped_chunk(VISIBLE_CHUNK, crowded["visible"])["text"].startswith("Seller payout notes")


def test_the_day_limit_applies_inside_every_query(crowded):
    from app.access.scope import Scope
    from app.retrieval.keyword_search import keyword_search
    from app.retrieval.scoped import scoped_chunks, scoped_search
    from app.retrieval.search import semantic_search

    before = Scope(frozenset({"hidden", "visible"}), 0)  # everything is dated day 1
    assert semantic_search(QUERY, before) == []
    assert keyword_search(QUERY, before) == []
    assert scoped_search(QUERY, before) == []
    assert scoped_chunks(before) == []


def test_an_empty_scope_returns_nothing_without_querying(offline_env, monkeypatch):
    from app.access.scope import Scope
    from app.retrieval import keyword_search as kw, scoped, search, vector_store

    def boom(*args, **kwargs):
        raise AssertionError("queried with an empty scope")

    for module in (vector_store, search, scoped):
        if hasattr(module, "get_collection"):
            monkeypatch.setattr(module, "get_collection", boom)
    monkeypatch.setattr(search, "generate_embeddings", boom)
    monkeypatch.setattr(kw, "get_connection", boom)

    empty = Scope(frozenset(), 9)
    assert search.semantic_search(QUERY, empty) == []
    assert kw.keyword_search(QUERY, empty) == []
    assert scoped.scoped_search(QUERY, empty) == []
    assert scoped.scoped_chunks(empty) == []
    assert scoped.scoped_chunk(VISIBLE_CHUNK, empty) is None
    assert scoped.scoped_graph(empty).number_of_nodes() == 0


@pytest.mark.parametrize("query", ["' OR 1=1", "NEAR(", "???", '"unclosed', "OR AND NOT", "text:payout*"])
def test_operator_and_punctuation_queries_return_a_list(crowded, query):
    from app.retrieval.keyword_search import keyword_search
    from app.retrieval.scoped import scoped_search
    from app.retrieval.search import semantic_search

    for search in (keyword_search, semantic_search, scoped_search):
        assert isinstance(search(query, crowded["both"]), list)


def test_keyword_words_are_matched_literally(crowded):
    from app.retrieval.keyword_search import keyword_search

    # Operators and wildcards in a question are ignored; only its words match.
    assert _ids(keyword_search("NOT forklifts*", crowded["both"])) == [VISIBLE_CHUNK]


# --- Graph per request -------------------------------------------------------

def test_a_nodes_description_never_comes_from_a_hidden_chunk(offline_env):
    from app.access.scope import Scope
    from app.graph.models import Entity, GraphExtraction
    from app.graph.storage import save_extraction
    from app.ingestion.pipeline import index_documents
    from app.retrieval.scoped import scoped_graph

    index_documents([
        _doc("a-hidden", "hidden", "Zephyr Board notes, private draft."),
        _doc("b-visible", "visible", "zephyr board notes, shared."),
    ])
    # Same entity in both chunks; only the hidden one has a description.
    save_extraction(GraphExtraction(entities=[
        Entity(name="Zephyr Board", entity_type="Project", description="Secret plan Quillmoor")]),
        "a-hidden_chunk_0")
    save_extraction(GraphExtraction(entities=[
        Entity(name="zephyr board", entity_type="Project", description="")]),
        "b-visible_chunk_0")

    merged = scoped_graph(Scope(frozenset({"hidden", "visible"}), 9))
    assert any("Quillmoor" in (d.get("description") or "") for _, d in merged.nodes(data=True))

    graph = scoped_graph(Scope(frozenset({"visible"}), 9))
    assert graph.number_of_nodes() == 1
    for name, data in graph.nodes(data=True):
        assert "Quillmoor" not in f"{name} {data}"


def test_scoped_graph_edges_come_only_from_visible_chunks(crowded):
    from app.retrieval.scoped import scoped_graph

    graph = scoped_graph(crowded["visible"])
    for _, _, data in graph.edges(data=True):
        assert data["source_chunk_id"] == VISIBLE_CHUNK


# --- Who may call what --------------------------------------------------------

CONTENT_ROUTES = [
    ("GET", "/status", None), ("GET", "/chunks", None), ("GET", "/chunks/x", None),
    ("GET", "/graph", None), ("POST", "/briefs/generate", {"question": "Why?"}),
    ("GET", "/collections", None), ("PUT", "/collections/x/level", {"level": "team"}),
    ("GET", "/access/team", None), ("GET", "/activity", None),
    ("POST", "/ai/test", {"prompt": "hi"}), ("POST", "/ingest/sample-data", None),
]


@pytest.mark.parametrize("method, path, body", CONTENT_ROUTES)
def test_every_content_route_needs_a_session(anon_client, method, path, body):
    assert anon_client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize("method, path, body", [
    ("POST", "/ai/test", {"prompt": "hi"}), ("POST", "/ingest/sample-data", None)])
def test_ai_test_and_sample_ingest_are_admin_only(empty_client, method, path, body):
    assert empty_client.request(method, path, json=body).status_code == 403


def test_admin_may_call_ai_test(empty_client):
    from conftest import sign_in

    sign_in(empty_client, "admin")
    response = empty_client.post("/ai/test", json={"prompt": "hi"})
    assert response.status_code == 200 and response.json()["model"] == "offline-rules-v1"


@pytest.mark.parametrize("question", ["' OR 1=1", "NEAR(", "???", '"unclosed'])
def test_a_brief_for_an_operator_question_is_never_a_500(client, question):
    from conftest import sign_in

    client.post("/leave")
    sign_in(client, "admin")
    assert client.post("/briefs/generate", json={"question": question}).status_code == 200


# --- The pipeline refuses chunks it can't scope ------------------------------

def test_indexing_refuses_a_document_without_collection_or_day(offline_env):
    from app.ingestion.models import Document
    from app.ingestion.pipeline import index_documents

    with pytest.raises(ValueError):
        index_documents([Document(id="x", source="note", source_type="project_document",
                                  text="no scope here", metadata={"day": 1})])
    with pytest.raises(ValueError):
        index_documents([Document(id="y", source="note", source_type="project_document",
                                  text="no day here", metadata={"collection_id": "c"})])


# --- Graph expansion doesn't depend on the hash seed ----------------------------

GRAPH_ORDER_SCRIPT = r'''
import json, sys
import networkx as nx
from app.access.scope import Scope
from app.ingestion.models import Document
from app.ingestion.pipeline import index_documents
from app.retrieval import graph_enhanced_search as ges

names = [f"Entity{c}" for c in "ABCDEFGHIJKLMN"]          # 14 entities, 14 candidate chunks
docs = [Document(id=f"doc-{i:02d}", source="note", source_type="project_document",
                 text=f"{name} notes: seller fee review, item {i}.",
                 metadata={"collection_id": "c", "day": 1, "filename": f"doc-{i:02d}"})
        for i, name in enumerate(names)]
index_documents(docs)

graph = nx.MultiDiGraph()
for i, name in enumerate(names):
    graph.add_edge(name, "Hub", relationship="part_of", source_chunk_id=f"doc-{i:02d}_chunk_0",
                   evidence=f"{name} is part of the hub", confidence=0.9)
    graph.add_edge("Hub", name, relationship="covers", source_chunk_id=f"doc-{i:02d}_chunk_0",
                   evidence=f"the hub covers {name}", confidence=0.9)

hit = {"id": "question-hit", "text": " ".join(names), "metadata": {"collection_id": "c"}}
ges.hybrid_search = lambda query, scope, top_k: [hit]
out = ges.graph_enhanced_search("seller fee review", Scope(frozenset({"c"}), 9), graph, max_graph_chunks=10)
print(json.dumps([[r["id"], [(c["source_entity"], c["relationship"], c["target_entity"]) for c in r["graph_context"]]]
                  for r in out]))
'''


def test_graph_expansion_is_the_same_under_any_hash_seed(tmp_path):
    """More candidates than max_graph_chunks: which survive, their order and their
    graph context must not depend on PYTHONHASHSEED (set iteration order)."""
    import json
    import os
    import subprocess
    import sys

    from conftest import REPO_ROOT

    runs = []
    for seed in ("1", "2", "3"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "COX_PROVIDER": "offline",
               "COX_STORAGE": str(tmp_path / f"seed-{seed}"), "COX_PREBUILT": ""}
        env.pop("COX_DATABASE_URL", None)
        run = subprocess.run([sys.executable, "-c", GRAPH_ORDER_SCRIPT], cwd=REPO_ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        assert run.returncode == 0, run.stderr[-2000:]
        runs.append(json.loads(run.stdout.strip().splitlines()[-1]))

    graph_only = [r for r in runs[0] if r[0] != "question-hit"]
    assert len(graph_only) == 10                      # 14 candidates, cut to 10
    assert runs[0] == runs[1] == runs[2]


# --- Chat retrieval: a preferred (newly shared) piece must clear a relevance floor

@pytest.fixture
def shared_pieces(offline_env, monkeypatch):
    """A relevant corpus, one shared collection near the question and one far from it."""
    from app.access.scope import Scope
    from app.ingestion.pipeline import index_documents
    from app.retrieval import scoped

    monkeypatch.setattr(scoped, "CHAT_PREFER_FLOOR", 20)
    docs = [_doc(f"base-{i:02d}", "base", f"Forklift pallet loading schedule for the north warehouse, shift {i}.")
            for i in range(8)]
    docs += [_doc(f"team-{k}", f"c{k}", f"North warehouse forklift pallet loading schedule, team {k} summary.")
             for k in range(6)]
    docs += [_doc("near", "near", "Dock maintenance log: pallets stacked, one forklift serviced, nothing else.")]
    docs += [_doc("far", "far", "Sourdough starter feeding notes: rye and spelt.")]
    docs += [_doc(f"noise-{i:02d}", "noise", f"Bakery schedule card {i}: flour, water, salt.")
             for i in range(10)]
    index_documents(docs)
    collections = {"base", "near", "far", "noise"} | {f"c{k}" for k in range(6)}
    return Scope(frozenset(collections), 9)


QUESTION = "When is the forklift pallet loading schedule for the north warehouse?"


def _collections(results):
    return {r["metadata"]["collection_id"] for r in results}


def test_a_shared_piece_near_the_question_gets_a_place(shared_pieces):
    from app.retrieval.scoped import chat_search

    assert "near" not in _collections(chat_search(QUESTION, shared_pieces))
    preferred = chat_search(QUESTION, shared_pieces, prefer=frozenset({"near"}))
    assert "near" in _collections(preferred)
    assert len([r for r in preferred if r["retrieval_methods"] == ["spread"]]) <= 5


def test_a_shared_piece_far_from_the_question_doesnt_ride_along(shared_pieces):
    from app.retrieval.scoped import chat_search

    plain = chat_search(QUESTION, shared_pieces)
    assert "far" not in _collections(plain)
    preferred = chat_search(QUESTION, shared_pieces, prefer=frozenset({"far"}))
    assert [r["id"] for r in preferred] == [r["id"] for r in plain]


def test_preferred_pieces_are_capped(shared_pieces):
    from app.retrieval.scoped import chat_search

    every = frozenset({"near", "far", "noise", "base"} | {f"c{k}" for k in range(6)})
    added = [r for r in chat_search(QUESTION, shared_pieces, prefer=every, extra_collections=2)
             if r["retrieval_methods"] == ["spread"]]
    assert len(added) <= 2
