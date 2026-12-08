"""Runtime configuration shared by every Co-X module.

Two settings matter:

- COX_PROVIDER: "openai", "offline", or unset (auto). Auto picks "openai" when
  OPENAI_API_KEY is set, otherwise "offline".
- COX_STORAGE: base folder for indexes and the graph. Default "storage".

Each provider gets its own storage folder (storage/openai, storage/offline).
Embeddings from different providers have different sizes, and offline graph
extractions must never be mistaken for cached OpenAI ones.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

VALID_PROVIDERS = ("openai", "offline")


def provider_name() -> str:
    """Return the active provider name: "openai" or "offline"."""
    choice = os.getenv("COX_PROVIDER", "").strip().lower()

    if choice in VALID_PROVIDERS:
        return choice

    if choice:
        raise RuntimeError(
            f"COX_PROVIDER must be one of {VALID_PROVIDERS}, got {choice!r}"
        )

    return "openai" if os.getenv("OPENAI_API_KEY") else "offline"


def storage_root() -> Path:
    """Folder that holds this provider's vector DB, keyword DB and graph."""
    base = Path(os.getenv("COX_STORAGE", "storage"))
    return base / provider_name()


def ingest_record_path() -> Path:
    """The last ingest's result, written by the pipeline and read by /status."""
    return storage_root() / "ingest.json"


def sample_data_dir() -> Path:
    return Path(os.getenv("COX_SAMPLE_DATA", "sample_data"))


def https_only() -> bool:
    """True when COX_HTTPS=1, which makes the session cookie Secure."""
    return os.getenv("COX_HTTPS") == "1"


def prebuilt_stamp_path() -> Path:
    """Fingerprint of the prebuilt file this storage was loaded from. Deleted
    by any other ingest, so the next boot reloads the prebuilt."""
    return storage_root() / "prebuilt.fingerprint"
