"""Offline provider, tested through the Provider seam (get_provider()) and the
old entry points that delegate to it. Expected values come from
docs/ground_truth.md and the literal text in sample_data/, never from
recomputing what the adapter does.
"""

import json
import math
import re
from pathlib import Path

import pytest

SAMPLE_DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture
def provider(offline_env):
    from app.providers import get_provider

    return get_provider()


def test_offline_provider_is_selected_and_labelled(provider):
    assert provider.name == "offline"
    assert provider.model == "offline-rules-v1"


def test_same_text_gives_the_same_normalized_embedding(provider):
    text = "Northstar currently expects the Orion display controller shipment to leave its facility on December 16, 2026."

    first, second = provider.embed([text, text])
    again = provider.embed([text])[0]

    assert len(first) == 384
    assert first == second == again
    assert math.isclose(math.sqrt(sum(x * x for x in first)), 1.0, rel_tol=1e-9)


def _cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sample_slack(message_id):
    messages = json.loads((SAMPLE_DATA / "slack_messages.json").read_text())
    return next(m["text"] for m in messages if m["id"] == message_id)


def _sample_email(email_id):
    emails = json.loads((SAMPLE_DATA / "emails.json").read_text())
    return next(e["body"] for e in emails if e["id"] == email_id)


def test_supplier_query_embeds_closer_to_the_northstar_update_than_to_an_unrelated_message(provider):
    query = "What is the latest supplier estimate for the Orion controller shipment?"
    northstar_update = _sample_email("email-002")   # Northstar's written shipment estimate
    pilot_planning = _sample_slack("slack-001")      # "use January 18 in planning", no supplier talk

    q, related, unrelated = provider.embed([query, northstar_update, pilot_planning])

    assert _cosine(q, related) > _cosine(q, unrelated)
    assert _cosine(q, related) > 0.3


def test_embedding_nothing_returns_nothing(provider):
    assert provider.embed([]) == []


def _meeting_chunk(filename):
    from app.ingestion.models import Document

    return Document(
        id=f"{filename}_chunk_0",
        source="meeting",
        source_type="meeting_transcript",
        text=(SAMPLE_DATA / filename).read_text().strip(),
        metadata={"filename": filename},
    )


def test_extraction_on_the_nov_2_meeting_finds_the_people_and_the_supplier(provider):
    chunk = _meeting_chunk("meeting_2026-11-02.txt")

    extraction = provider.extract_graph(chunk)
    names = {entity.name for entity in extraction.entities}

    # docs/ground_truth.md: people and supplier
    assert {"Maya Chen", "Leo Martinez", "Priya Nair", "Northstar"} <= names
    assert extraction.relationships, "expected at least one relationship"


def test_every_extracted_relationship_quotes_the_chunk_and_stays_low_confidence(provider):
    chunk = _meeting_chunk("meeting_2026-11-02.txt")

    extraction = provider.extract_graph(chunk)
    names = {entity.name for entity in extraction.entities}

    for rel in extraction.relationships:
        assert rel.evidence and rel.evidence in chunk.text
        assert rel.source_chunk_id == chunk.id
        assert rel.confidence <= 0.6
        assert rel.source_entity in names and rel.target_entity in names


def test_extraction_links_leo_to_his_november_5_follow_up(provider):
    # Meeting outcome: "Leo owns confirmation of partial shipment by November 5."
    chunk = _meeting_chunk("meeting_2026-11-02.txt")

    extraction = provider.extract_graph(chunk)

    assert any(
        rel.source_entity == "Leo Martinez" and rel.target_entity == "November 5"
        for rel in extraction.relationships
    )


def test_old_entry_points_delegate_to_the_offline_provider(offline_env):
    from app.graph.extractor import extract_graph_from_chunk
    from app.retrieval.embeddings import generate_embeddings
    from app.synthesis.llm import ask_llm, get_model

    assert get_model() == "offline-rules-v1"
    assert "offline" in ask_llm("Say hello").casefold()

    vectors = generate_embeddings(["Northstar shipment estimate", "Northstar shipment estimate"])
    assert len(vectors) == 2 and len(vectors[0]) == 384 and vectors[0] == vectors[1]
    assert generate_embeddings([]) == []

    names = {e.name for e in extract_graph_from_chunk(_meeting_chunk("meeting_2026-11-02.txt")).entities}
    assert "Northstar" in names


def test_full_sample_ingest_runs_offline(ingested_env):
    result = ingested_env["ingest"]

    assert result["status"] == "success"
    assert result["documents_loaded"] >= 15   # 7 Slack + 4 email + 2 meetings + PDF + DOCX
    assert result["vector_records"] == result["unique_chunks"]
    assert result["graph_nodes"] > 0
    assert result["graph_relationships"] > 0


BRIEF_KEYS = {"answer", "key_points", "risks", "action_items", "sources", "cited_chunk_ids"}

# docs/ground_truth.md: "Confirmed decision to postpone: None."
APPROVED_POSTPONEMENT = re.compile(
    r"postpone\w*\s+(?:was|has been|is|were)\s+approved"
    r"|approved\s+(?:the\s+|a\s+)?postpone"
    r"|decided\s+to\s+postpone"
    r"|pilot\s+(?:is|has been|was)\s+postponed",
    re.IGNORECASE,
)


def _evidence():
    meeting = (SAMPLE_DATA / "meeting_2026-11-02.txt").read_text().strip()
    return [
        {"chunk_id": "meeting_2026-11-02.txt_chunk_0", "source": "meeting",
         "label": "meeting_2026-11-02.txt", "text": meeting, "graph_context": []},
        {"chunk_id": "email-002_chunk_0", "source": "email",
         "label": "Written update: Orion controller shipment", "text": _sample_email("email-002"),
         "graph_context": []},
        {"chunk_id": "slack-006_chunk_0", "source": "slack",
         "label": "#project-orion · Priya Nair", "text": _sample_slack("slack-006"),
         "graph_context": []},
    ]


def _all_strings(brief):
    yield brief["answer"]
    for key in ("key_points", "risks", "action_items", "sources"):
        yield from brief[key]


def test_offline_brief_has_every_key_and_only_quotes_the_evidence(provider):
    evidence = _evidence()

    brief = provider.synthesize("Has the team decided to postpone the pilot?", evidence)

    assert set(brief) == BRIEF_KEYS
    assert brief["key_points"], "expected at least one key point"
    assert "offline" in brief["answer"].casefold()
    for key in ("key_points", "risks", "action_items"):
        for line in brief[key]:
            assert any(line in item["text"] for item in evidence), f"{key} not quoted: {line!r}"
    assert brief["cited_chunk_ids"]
    assert set(brief["cited_chunk_ids"]) <= {item["chunk_id"] for item in evidence}
    assert set(brief["sources"]) <= {item["label"] for item in evidence}


def test_offline_brief_never_claims_postponement_was_approved(provider):
    for question in (
        "Has the team decided to postpone the pilot?",
        "Was the postponement approved?",
        "Summarize the project for a leadership meeting, with source citations.",
    ):
        brief = provider.synthesize(question, _evidence())
        for line in _all_strings(brief):
            assert not APPROVED_POSTPONEMENT.search(line), line


def test_offline_brief_keeps_the_estimate_as_a_risk_and_leo_as_an_owner(provider):
    brief = provider.synthesize("What is the latest supplier information, and who owns the next actions?", _evidence())

    # ground truth: the December 16 date is an estimate, not guaranteed
    assert any("not a guaranteed delivery date" in risk for risk in brief["risks"])
    # ground truth: Leo owns the partial-shipment confirmation by November 5
    assert any("Leo" in action and "November 5" in action for action in brief["action_items"])


def test_offline_brief_with_no_evidence_says_so_and_cites_nothing(provider):
    brief = provider.synthesize("Why is the pilot at risk?", [])

    assert set(brief) == BRIEF_KEYS
    assert "offline" in brief["answer"].casefold()
    for key in ("key_points", "risks", "action_items", "sources", "cited_chunk_ids"):
        assert brief[key] == []


def test_generate_answer_builds_labelled_evidence_and_returns_the_six_keys(offline_env):
    from app.synthesis.answer_generator import generate_answer

    # Shape of graph_enhanced_search() results: chunk id, text, Chroma metadata.
    retrieved = [
        {"id": "email-002_chunk_0", "text": _sample_email("email-002"),
         "metadata": {"source": "email", "source_type": "email",
                      "subject": "Written update: Orion controller shipment"},
         "graph_context": []},
        {"id": "slack-006_chunk_0", "text": _sample_slack("slack-006"),
         "metadata": {"source": "slack", "source_type": "slack_message",
                      "channel": "project-orion", "author": "Priya Nair"},
         "graph_context": []},
    ]

    brief = generate_answer("Has anyone approved moving the January 18 pilot?", retrieved)

    assert set(brief) == BRIEF_KEYS
    assert set(brief["cited_chunk_ids"]) <= {"email-002_chunk_0", "slack-006_chunk_0"}
    assert "slack-006_chunk_0" in brief["cited_chunk_ids"]
    # CONTRACT.md labels: email subject, "#channel · author" for Slack
    assert "#project-orion · Priya Nair" in brief["sources"]
    assert set(brief["sources"]) <= {"Written update: Orion controller shipment", "#project-orion · Priya Nair"}


def test_offline_mode_works_when_the_openai_package_is_missing(offline_env):
    import subprocess
    import sys

    script = (
        "import sys; sys.modules['openai'] = None\n"   # any 'import openai' now fails
        "from app.retrieval.embeddings import generate_embeddings\n"
        "from app.synthesis.llm import ask_llm, get_model\n"
        "from app.synthesis.answer_generator import generate_answer\n"
        "assert len(generate_embeddings(['Northstar'])[0]) == 384\n"
        "assert get_model() == 'offline-rules-v1'\n"
        "ask_llm('hi')\n"
        "generate_answer('Why is the pilot at risk?', [])\n"
    )
    repo_root = Path(__file__).resolve().parent.parent
    run = subprocess.run([sys.executable, "-W", "ignore", "-c", script],
                         cwd=repo_root, capture_output=True, text=True)

    assert run.returncode == 0, run.stderr


def test_openai_brief_defaults_dropped_keys_and_drops_unknown_citations(monkeypatch):
    from app.providers.openai_provider import OpenAIProvider

    # A model reply that omits most keys and cites a chunk that wasn't in the evidence.
    reply = json.dumps({"answer": "January 18 is still the working target.",
                        "cited_chunk_ids": ["slack-006_chunk_0", "made-up_chunk_9"]})
    monkeypatch.setattr(OpenAIProvider, "complete", lambda self, prompt: reply)

    brief = OpenAIProvider().synthesize("Status?", _evidence())

    assert set(brief) == BRIEF_KEYS
    assert brief["key_points"] == brief["risks"] == brief["action_items"] == brief["sources"] == []
    assert brief["cited_chunk_ids"] == ["slack-006_chunk_0"]


def _loaded_text(document_id):
    from app.ingestion.collection_loader import load_all_documents

    return next(d.text for d in load_all_documents(SAMPLE_DATA) if d.id == document_id).strip()


def _evidence_with_pdf():
    return [
        {"chunk_id": "project_orion_brief.pdf_chunk_0", "source": "pdf",
         "label": "project_orion_brief.pdf", "text": _loaded_text("project_orion_brief.pdf"),
         "graph_context": []},
        {"chunk_id": "northstar_supplier_update.docx_chunk_0", "source": "docx",
         "label": "northstar_supplier_update.docx",
         "text": _loaded_text("northstar_supplier_update.docx"), "graph_context": []},
    ] + _evidence()


def test_offline_actions_are_owned_commitments_not_supplier_estimates(provider):
    brief = provider.synthesize("Who owns the next actions?", _evidence_with_pdf())
    actions = brief["action_items"]

    # The PDF's "the shipment will leave its facility on December 16" is an estimate.
    assert not any("will leave" in action for action in actions)
    assert not any("estimate" in action.casefold() for action in actions)
    # ground_truth.md owners: Leo by Nov 5, Priya by Nov 6, Maya the pilot-date decision
    assert any("Leo" in a and "November 5" in a for a in actions)
    assert any("Priya" in a and "November 6" in a for a in actions)
    assert any("Maya" in a and re.search(r"decide|decision", a) for a in actions)
    for action in actions:
        assert re.search(r"\b(?:Leo|Priya|Maya)\b|\bI will\b", action), action


def test_offline_key_points_skip_title_and_heading_lines(provider):
    brief = provider.synthesize(
        "Summarize the Project Orion infotainment pilot brief and the Northstar supplier update.",
        _evidence_with_pdf(),
    )
    lines = brief["key_points"] + brief["risks"] + brief["action_items"]

    for heading in ("Project Orion — Infotainment Pilot Brief", "Northstar Supplier Update — Project Orion",
                    "Key dependency", "Decision status", "Partial shipment", "Co-X interpretation note"):
        assert heading not in lines
    assert brief["key_points"]


def test_the_month_may_is_not_a_risk_but_the_word_may_is(provider):
    evidence = [{
        "chunk_id": "note_chunk_0", "source": "slack", "label": "#project-orion · Maya Chen",
        "text": "The supplier kickoff happened in May with every owner present. "
                "The shipment may slip past the integration window.",
        "graph_context": [],
    }]
    brief = provider.synthesize("When did the supplier kickoff happen and could the shipment slip?", evidence)
    assert "The shipment may slip past the integration window." in brief["risks"]
    assert "The supplier kickoff happened in May with every owner present." not in brief["risks"]


def test_sources_never_invent_a_name_for_an_unlabelled_chunk(provider):
    evidence = [{
        "chunk_id": "orphan_chunk_0", "source": "", "label": "",
        "text": "The current working pilot target is January 18, 2027.",
        "graph_context": [],
    }]
    brief = provider.synthesize("What is the pilot target?", evidence)
    assert "Unknown" not in brief["sources"]
    assert brief["sources"] == ["orphan_chunk_0"]
