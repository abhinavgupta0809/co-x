"""HTTP API seam (docs/CONTRACT.md section 2).

Every test talks to the app through FastAPI's TestClient only, signed in as
the Orion test member (see conftest.py) unless it says otherwise. Expected values
come from docs/ground_truth.md and the literal files in sample_data/.
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from conftest import sign_in

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_home_keeps_running_status_and_points_at_the_app(empty_client):
    body = empty_client.get("/").json()

    assert body["project"] == "Co-X"
    assert body["status"] == "running"
    assert body["app"] == "/app/"


def test_app_refuses_to_start_with_an_invalid_provider():
    # uvicorn imports app.main, so a bad COX_PROVIDER must fail that import
    # with the clear config error, not 500 later on the first /status call.
    env = {**os.environ, "COX_PROVIDER": "bogus", "PYTHONWARNINGS": "ignore"}

    run = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120,
    )

    assert run.returncode != 0
    assert "RuntimeError: COX_PROVIDER must be one of ('openai', 'offline'), got 'bogus'" in run.stderr


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:8101"])
def test_cors_allows_local_origins_on_any_port(empty_client, origin):
    response = empty_client.get("/health", headers={"Origin": origin})

    assert response.headers.get("access-control-allow-origin") == origin


def test_cors_rejects_other_origins(empty_client):
    response = empty_client.get("/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.skipif(
    not (REPO_ROOT / "frontend" / "index.html").exists(),
    reason="frontend/index.html not built yet",
)
def test_app_serves_the_frontend_html(empty_client):
    response = empty_client.get("/app/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_status_before_ingest_reports_offline_provider_and_nothing_indexed(empty_client):
    response = empty_client.get("/status")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "provider": "offline",
        "model": "offline-rules-v1",
        "indexed": False,
        "last_ingest": None,
    }


# sample_data/ holds 7 Slack messages, 4 emails, 2 meeting transcripts, 1 PDF, 1 DOCX.
SAMPLE_DOCUMENT_COUNT = 15


def test_ingest_reports_provider_and_time_and_status_reads_it_back(empty_client):
    sign_in(empty_client, "admin")  # sample ingest is admin only
    ingest = empty_client.post("/ingest/sample-data")

    assert ingest.status_code == 200
    body = ingest.json()
    assert body["status"] == "success"
    assert body["provider"] == "offline"
    assert body["documents_loaded"] == SAMPLE_DOCUMENT_COUNT
    datetime.fromisoformat(body["ingested_at"])  # raises if not ISO 8601

    status = empty_client.get("/status").json()
    assert status["indexed"] is True
    assert status["last_ingest"] == body


SOURCE_TYPES = {
    "slack_message",
    "email",
    "meeting_transcript",
    "project_document",
    "supplier_document",
}

# Timestamped chunks in time order (read off sample_data/*.json), then the
# four files with no timestamp, by id.
EXPECTED_CHUNK_ORDER = [
    "slack-001_chunk_0",  # 2026-10-27T09:12-04:00
    "slack-002_chunk_0",  # 2026-10-28T14:05-04:00
    "email-001_chunk_0",  # 2026-10-28T16:10-04:00
    "slack-003_chunk_0",  # 2026-10-29T10:20-04:00
    "slack-004_chunk_0",  # 2026-10-30T11:40-04:00
    "email-002_chunk_0",  # 2026-11-02T08:20-05:00
    "slack-005_chunk_0",  # 2026-11-02T08:55-05:00
    "slack-006_chunk_0",  # 2026-11-02T13:15-05:00
    "email-003_chunk_0",  # 2026-11-02T15:05-05:00
    "email-004_chunk_0",  # 2026-11-03T07:45-05:00
    "slack-007_chunk_0",  # 2026-11-03T08:30-05:00
    "meeting_2026-10-29.txt_chunk_0",
    "meeting_2026-11-02.txt_chunk_0",
    "northstar_supplier_update.docx_chunk_0",
    "project_orion_brief.pdf_chunk_0",
]

CHUNK_LIST_KEYS = {"id", "source", "source_type", "label", "author", "timestamp", "preview", "chars"}


def test_chunks_before_ingest_is_empty_and_not_indexed(empty_client):
    assert empty_client.get("/chunks").json() == {"indexed": False, "chunks": []}


def test_chunks_cover_every_source_type_in_time_order(client):
    body = client.get("/chunks").json()

    assert body["indexed"] is True
    assert [chunk["id"] for chunk in body["chunks"]] == EXPECTED_CHUNK_ORDER
    assert {chunk["source_type"] for chunk in body["chunks"]} == SOURCE_TYPES
    for chunk in body["chunks"]:
        assert set(chunk) == CHUNK_LIST_KEYS
        assert len(chunk["preview"]) <= 220
        assert chunk["chars"] >= len(chunk["preview"])


@pytest.mark.parametrize(
    "chunk_id, label",
    [
        ("email-001_chunk_0", "Orion display controller - revised estimate"),
        ("email-004_chunk_0", "Orion review - agenda and decision status"),
        ("slack-001_chunk_0", "#project-orion · Maya Chen"),
        ("slack-007_chunk_0", "#leadership-updates · Maya Chen"),
        ("meeting_2026-11-02.txt_chunk_0", "meeting_2026-11-02.txt"),
        ("project_orion_brief.pdf_chunk_0", "project_orion_brief.pdf"),
        ("northstar_supplier_update.docx_chunk_0", "northstar_supplier_update.docx"),
    ],
)
def test_chunk_labels_are_readable(client, chunk_id, label):
    chunks = {chunk["id"]: chunk for chunk in client.get("/chunks").json()["chunks"]}

    assert chunks[chunk_id]["label"] == label


def test_long_chunk_preview_is_cut_to_220_chars(client):
    chunks = {chunk["id"]: chunk for chunk in client.get("/chunks").json()["chunks"]}
    meeting = chunks["meeting_2026-11-02.txt_chunk_0"]

    assert meeting["preview"].startswith("Meeting: Project Orion Supplier and Schedule Check-in")
    assert len(meeting["preview"]) == 220
    assert meeting["chars"] > 220


def test_chunk_detail_returns_full_text_and_metadata(client):
    response = client.get("/chunks/meeting_2026-11-02.txt_chunk_0")

    assert response.status_code == 200
    chunk = response.json()
    assert set(chunk) == {"id", "source", "source_type", "label", "author", "timestamp", "text", "metadata"}
    assert chunk["id"] == "meeting_2026-11-02.txt_chunk_0"
    assert chunk["source"] == "meeting"
    assert chunk["source_type"] == "meeting_transcript"
    assert chunk["label"] == "meeting_2026-11-02.txt"
    assert chunk["timestamp"] is None
    assert "Keep January 18 as the working target, but flag it as at risk." in chunk["text"]
    assert chunk["metadata"]["filename"] == "meeting_2026-11-02.txt"


def test_email_chunk_detail_carries_author_and_timestamp(client):
    chunk = client.get("/chunks/email-002_chunk_0").json()

    assert chunk["author"] == "supplier.contact@example.test"
    assert chunk["timestamp"] == "2026-11-02T08:20:00-05:00"
    assert chunk["label"] == "Written update: Orion controller shipment"
    assert "This is an estimate and not a guaranteed delivery date." in chunk["text"]


def test_unknown_chunk_is_404_with_its_id(client):
    response = client.get("/chunks/no-such-chunk")

    assert response.status_code == 404
    assert response.json() == {"detail": "Chunk not found: no-such-chunk"}


def test_graph_before_ingest_is_empty_and_not_indexed(empty_client):
    assert empty_client.get("/graph").json() == {
        "indexed": False,
        "nodes": [],
        "relationships": [],
    }


def test_graph_has_the_people_and_supplier_from_ground_truth(client):
    body = client.get("/graph").json()

    assert body["indexed"] is True
    node_ids = {node["id"] for node in body["nodes"]}
    assert {"Maya Chen", "Leo Martinez", "Priya Nair", "Northstar"} <= node_ids
    for node in body["nodes"]:
        assert set(node) == {"id", "entity_type", "description", "degree"}


# Recorded from an offline ingest of sample_data/ (20 nodes, 37 relationships).
# Places 5-7 tie on degree 5, so they also pin the id tie-break.
EXPECTED_TOP_NODES = [
    ("Project Orion", 15),
    ("Northstar", 13),
    ("Leo Martinez", 7),
    ("January 18", 6),
    ("Display Controller", 5),
    ("Maya Chen", 5),
    ("Priya Nair", 5),
]


def test_graph_nodes_lead_with_the_most_connected_entities(client):
    nodes = client.get("/graph").json()["nodes"]

    top = [(node["id"], node["degree"]) for node in nodes[: len(EXPECTED_TOP_NODES)]]
    assert top == EXPECTED_TOP_NODES


def test_every_relationship_points_at_a_real_chunk_and_quotes_it(client):
    body = client.get("/graph").json()
    node_ids = {node["id"] for node in body["nodes"]}

    assert body["relationships"], "offline extraction should find relationships"
    assert len({rel["id"] for rel in body["relationships"]}) == len(body["relationships"])

    for rel in body["relationships"]:
        assert set(rel) == {"id", "source", "target", "relationship", "evidence", "source_chunk_id", "confidence"}
        assert isinstance(rel["id"], int)
        assert rel["source"] in node_ids and rel["target"] in node_ids

        chunk = client.get(f"/chunks/{rel['source_chunk_id']}")
        assert chunk.status_code == 200, rel
        assert rel["evidence"] in chunk.json()["text"], rel


EMPTY_KB_DETAIL = "Knowledge base is empty. Run POST /ingest/sample-data first."
POSTPONE_QUESTION = "Has the team decided to postpone the pilot?"
EVIDENCE_KEYS = {
    "chunk_id", "source", "source_type", "label", "text",
    "author", "timestamp", "retrieval_methods", "graph_context",
}


@pytest.fixture
def admin_client(client):
    """The brief route is admin only; the admin reads the team room."""
    client.post("/leave")
    sign_in(client, "admin")
    return client


@pytest.fixture
def empty_admin(empty_client):
    empty_client.post("/leave")
    sign_in(empty_client, "admin")
    return empty_client


def test_brief_is_403_for_a_member(client):
    response = client.post("/briefs/generate", json={"question": POSTPONE_QUESTION})
    assert response.status_code == 403


def test_brief_on_empty_knowledge_base_is_409(empty_admin):
    response = empty_admin.post("/briefs/generate", json={"question": POSTPONE_QUESTION})

    assert response.status_code == 409
    assert response.json() == {"detail": EMPTY_KB_DETAIL}


@pytest.mark.parametrize("question", ["", "   "])
def test_brief_with_blank_question_is_422(admin_client, question):
    response = admin_client.post("/briefs/generate", json={"question": question})

    assert response.status_code == 422


@pytest.fixture
def postpone_brief(admin_client):
    response = admin_client.post("/briefs/generate", json={"question": POSTPONE_QUESTION})
    assert response.status_code == 200, response.text
    return response.json()


def test_brief_has_synthesis_fields_and_provider_details(postpone_brief):
    assert isinstance(postpone_brief["answer"], str) and postpone_brief["answer"]
    for key in ("key_points", "risks", "action_items", "sources", "cited_chunk_ids"):
        assert isinstance(postpone_brief[key], list), key
    assert postpone_brief["provider"] == "offline"
    assert postpone_brief["model"] == "offline-rules-v1"
    assert isinstance(postpone_brief["elapsed_ms"], int)
    assert postpone_brief["elapsed_ms"] >= 0


def test_brief_evidence_resolves_to_real_chunks_with_the_same_label(admin_client, postpone_brief):
    assert postpone_brief["evidence"]

    for item in postpone_brief["evidence"]:
        assert set(item) == EVIDENCE_KEYS
        assert item["source_type"] in SOURCE_TYPES
        assert item["retrieval_methods"]

        chunk = admin_client.get(f"/chunks/{item['chunk_id']}")
        assert chunk.status_code == 200, item["chunk_id"]
        assert chunk.json()["label"] == item["label"]
        assert chunk.json()["text"] == item["text"]


def test_brief_cites_only_chunks_it_was_given(postpone_brief):
    evidence_ids = {item["chunk_id"] for item in postpone_brief["evidence"]}

    assert set(postpone_brief["cited_chunk_ids"]) <= evidence_ids


def test_postpone_brief_retrieves_the_no_approval_statements(postpone_brief):
    # docs/ground_truth.md: "Confirmed decision to postpone: None."
    texts = " ".join(item["text"] for item in postpone_brief["evidence"])

    assert (
        "No revised pilot date has been approved" in texts
        or "No one has approved moving the January 18 pilot yet" in texts
    )
