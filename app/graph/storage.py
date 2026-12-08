import json
from pathlib import Path

from app.config import storage_root
from app.graph.models import GraphExtraction


def graph_dir() -> Path:
    return storage_root() / "graph"


def extractions_dir() -> Path:
    return graph_dir() / "extractions"


def save_extraction(extraction, chunk_id: str):
    """Save one chunk's AI extraction as JSON."""

    extractions_dir().mkdir(parents=True, exist_ok=True)

    path = extractions_dir() / f"{chunk_id}.json"

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            extraction.model_dump(),
            file,
            indent=2,
            ensure_ascii=False,
        )


# receives a chunk ID.
# checks whether a JSON file for that chunk exists.
# if the file doesn't exist, it returns None.
# if the file exists, it reads the JSON and converts it back into a GraphExtraction object using Pydantic.

def load_extraction(chunk_id: str) -> GraphExtraction | None:
    """Load a previously saved extraction for a chunk."""

    path = extractions_dir() / f"{chunk_id}.json"

    if not path.exists():
        return None

    with path.open("r", encoding="utf-8") as file:
        extraction_data = json.load(file)

    return GraphExtraction.model_validate(extraction_data)
