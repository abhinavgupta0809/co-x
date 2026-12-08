"""Shared fixtures. Every test runs on the offline provider in a temp folder,
so the suite never calls OpenAI and never touches ./storage.

- offline_env: fresh, empty storage for one test (nothing ingested).
- ingested_env: sample data ingested once per session; reuse it for read-only tests.
- client: a TestClient bound to ingested_env, signed in as the test member.
- empty_client: a TestClient bound to an empty knowledge base, signed in as the test member.
- anon_client: a TestClient with no session.

Project Orion (sample_data/) is a test fixture: one test member, "tester",
owns one team-level collection, "orion", dated day 1. The pipeline tags the
Orion chunks; seed_test_member() adds the member and the collection row.
"""

import contextlib
import hashlib
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DATA = REPO_ROOT / "sample_data"
DEMO_DATA = REPO_ROOT / "demo_data" / "refoldly"

TEST_MEMBER = "tester"
CODES = {k: f"test-code-{k}-0123456789" for k in
         ["rina", "theo", "ishan", "dalia", "peter", "admin", TEST_MEMBER]}

ENV_KEYS = ("COX_PROVIDER", "COX_STORAGE", "COX_SAMPLE_DATA", "COX_DEMO_DATA",
            "COX_CODE_HASHES", "COX_DATABASE_URL", "COX_PREBUILT")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _set_env(storage: Path) -> dict:
    previous = {k: os.environ.get(k) for k in ENV_KEYS}
    os.environ["COX_PROVIDER"] = "offline"
    os.environ["COX_STORAGE"] = str(storage)
    os.environ["COX_SAMPLE_DATA"] = str(SAMPLE_DATA)
    os.environ["COX_DEMO_DATA"] = str(DEMO_DATA)
    # No shipped index in tests unless a test points COX_PREBUILT at one.
    os.environ["COX_PREBUILT"] = ""
    os.environ["COX_CODE_HASHES"] = ",".join(f"{k}:{_sha(c)}" for k, c in CODES.items())
    # The state database lives under the storage folder, never a real one.
    os.environ.pop("COX_DATABASE_URL", None)
    _reset_provider_cache()
    return previous


def _restore_env(previous: dict) -> None:
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _reset_provider_cache()


def _reset_provider_cache() -> None:
    try:
        from app.providers import get_provider
    except ImportError:
        return
    cache_clear = getattr(get_provider, "cache_clear", None)
    if cache_clear:
        cache_clear()


@contextlib.contextmanager
def use_env(storage: Path):
    """Point the app at `storage` (index and state database) for a block."""
    previous = _set_env(storage)
    try:
        yield storage
    finally:
        _restore_env(previous)


def seed_test_member() -> None:
    """Add the Orion test member and its one team collection to the state DB."""
    from app.ingestion.pipeline import ORION_COLLECTION_ID
    from app.store import repo, schema as t
    from app.store.db import app_engine

    engine = app_engine()
    with engine.begin() as conn:
        conn.execute(repo.insert(conn, t.members).values(
            key=TEST_MEMBER, name="Test Member", title="Tester", role="product",
            code_hash=_sha(CODES[TEST_MEMBER])))
        conn.execute(repo.insert(conn, t.collections).values(
            id=ORION_COLLECTION_ID, owner=TEST_MEMBER, name="Project Orion",
            starting_level="team", level="team"))


def sign_in(client, who: str):
    response = client.post("/join", json={"code": CODES[who]})
    assert response.status_code == 200, response.text
    return response


@pytest.fixture
def offline_env(tmp_path):
    with use_env(tmp_path / "storage") as storage:
        yield storage


@pytest.fixture(scope="session")
def ingested_env(tmp_path_factory):
    storage = tmp_path_factory.mktemp("ingested") / "storage"

    with use_env(storage):
        from app.ingestion.pipeline import initialize_sample_data

        result = initialize_sample_data()
        seed_test_member()
        yield {"storage": storage, "ingest": result}


@pytest.fixture
def client(ingested_env):
    # Session env can be clobbered by a function-level offline_env; re-assert it.
    with use_env(ingested_env["storage"]):
        from fastapi.testclient import TestClient
        from app.main import app

        with TestClient(app) as test_client:
            sign_in(test_client, TEST_MEMBER)
            yield test_client


@pytest.fixture
def empty_client(offline_env):
    from fastapi.testclient import TestClient
    from app.main import app

    seed_test_member()
    with TestClient(app) as test_client:
        sign_in(test_client, TEST_MEMBER)
        yield test_client


@pytest.fixture
def anon_client(offline_env):
    """No session at all."""
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Chat: the Refoldly prebuilt index in one temp storage, five signed-in members.
# ---------------------------------------------------------------------------

MEMBER_KEYS = ("rina", "theo", "ishan", "dalia", "peter")


@pytest.fixture(scope="session")
def refoldly_storage(tmp_path_factory):
    """The offline prebuilt loaded once into a temp storage (no model call)."""
    storage = tmp_path_factory.mktemp("refoldly") / "storage"
    with use_env(storage):
        from app.ingestion.prebuilt import load_prebuilt

        load_prebuilt("offline", REPO_ROOT / "prebuilt" / "offline" / "chunks.jsonl")
    return storage


class TeamWorld:
    """Five TestClients on one state, plus small helpers. Day starts at 13."""

    def __init__(self, clients):
        self.c = clients

    def wait(self, timeout: float = 20):
        from app.chat import queue as chat_queue

        assert chat_queue.wait_idle(timeout), "chat queue still busy"

    def level(self, owner: str, collection_id: str, level: str):
        r = self.c[owner].put(f"/collections/{collection_id}/level", json={"level": level})
        assert r.status_code == 200, r.text

    def share(self, owner: str, collection_id: str):
        self.level(owner, collection_id, "team")

    def day(self, day: int):
        r = self.c["rina"].post("/day", json={"day": day})
        assert r.status_code == 200, r.text

    def post(self, who: str, room: str, text: str):
        return self.c[who].post(f"/rooms/{room}/messages", json={"text": text})

    def ask(self, who: str, room: str, text: str) -> dict:
        r = self.post(who, room, text)
        assert r.status_code == 200, r.text
        self.wait()
        return self.message(who, room, r.json()["reply"]["id"])

    def thread(self, who: str, room: str, after: int = 0) -> dict:
        r = self.c[who].get(f"/rooms/{room}/messages", params={"after": after})
        assert r.status_code == 200, r.text
        return r.json()

    def message(self, who: str, room: str, message_id: int) -> dict:
        found = [m for m in self.thread(who, room)["messages"] if m["id"] == message_id]
        assert found, f"message {message_id} not visible to {who} in {room}"
        return found[0]


@pytest.fixture
def team(refoldly_storage, monkeypatch):
    """Fresh chat state on the Refoldly index: starting levels, day 13, no messages."""
    with use_env(refoldly_storage):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.store import repo
        from app.store.db import app_engine

        monkeypatch.setenv("COX_ANSWER_TIMEOUT", "20")
        repo.reset(app_engine())
        repo.set_day(app_engine(), 13)
        with contextlib.ExitStack() as stack:
            clients = {}
            for key in MEMBER_KEYS:
                clients[key] = stack.enter_context(TestClient(app))
                sign_in(clients[key], key)
            world = TeamWorld(clients)
            yield world
            world.wait()
