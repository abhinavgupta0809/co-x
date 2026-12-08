# Loads the Refoldly demo dataset as Documents. Every Document carries the
# access metadata (collection_id, owner, day) that later tasks enforce.

from pathlib import Path

from app.ingestion.loaders import load_file, load_json
from app.ingestion.models import Document


def _member_keys(manifest: dict) -> dict[str, str]:
    return {p["name"]: p["key"] for p in manifest["people"]}


def _manifest(data_dir: Path) -> dict:
    return load_json(Path(data_dir) / "manifest.json")


def load_collections(data_dir: Path) -> list[dict]:
    manifest = _manifest(data_dir)
    keys = _member_keys(manifest)
    return [
        {
            "id": c["id"],
            "owner": keys[c["owner"]],
            "name": c["name"],
            "starting_level": c["starting_level"],
            "clue": c["clue"],
        }
        for c in manifest["collections"]
    ]


def _json_records(data_dir: Path, filename: str) -> dict[str, dict]:
    return {r["id"]: r for r in load_json(data_dir / filename)}


def _email_text(record: dict) -> str:
    return (
        f"Subject: {record['subject']}\n"
        f"From: {record['from']}\n"
        f"To: {', '.join(record['to'])}\n\n"
        f"{record['body']}"
    )


def load_refoldly(data_dir: Path) -> list[Document]:
    data_dir = Path(data_dir)
    manifest = _manifest(data_dir)
    keys = _member_keys(manifest)
    emails = _json_records(data_dir, "emails.json")
    slack = _json_records(data_dir, "slack_messages.json")

    documents = []

    for item in manifest["items"]:
        kind = item["type"]
        if kind == "email":
            text = _email_text(emails[item["id"]])
        elif kind == "slack_message":
            text = slack[item["id"]]["text"]
        else:
            # meetings are .txt, documents are .docx/.pdf/.xlsx
            text = load_file(data_dir / item["file"])

        documents.append(
            Document(
                id=item["id"],
                source=item["file"],
                source_type=kind,
                text=text,
                timestamp=item.get("timestamp"),
                author=item.get("author"),
                metadata={
                    "collection_id": item["collection"],
                    "owner": keys[item["owner"]],
                    "day": item["day"],
                    "topics": item.get("topics", []),
                    "title": item["title"],
                    "outcome": item.get("outcome"),
                    "outcome_day": item.get("outcome_day"),
                    "synthetic": True,
                },
            )
        )

    return documents
