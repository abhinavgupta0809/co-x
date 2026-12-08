"""Members, sign-in by code, story day, reset and persistence."""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.store import repo, schema as t
from app.store.db import get_engine

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "demo_data" / "refoldly"
CODES = {k: f"test-code-{k}-0123456789" for k in
         ["rina", "theo", "ishan", "dalia", "peter", "admin"]}


def _h(code):
    return hashlib.sha256(code.encode()).hexdigest()


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("COX_PROVIDER", "offline")
    monkeypatch.setenv("COX_STORAGE", str(tmp_path / "storage"))
    monkeypatch.setenv("COX_DATABASE_URL", f"sqlite:///{tmp_path / 'state.db'}")
    monkeypatch.setenv("COX_DEMO_DATA", str(DATA_DIR))
    monkeypatch.setenv("COX_CODE_HASHES", ",".join(f"{k}:{_h(c)}" for k, c in CODES.items()))
    monkeypatch.delenv("COX_HTTPS", raising=False)
    from app.api import session as api_session
    from app.store import db
    db._ready.clear()
    api_session.clear_rate_limit()
    yield tmp_path
    db._ready.clear()
    api_session.clear_rate_limit()


@pytest.fixture
def client(app_env):
    from app.main import app
    with TestClient(app) as c:
        yield c


def join(client, who):
    r = client.post("/join", json={"code": CODES[who]})
    assert r.status_code == 200, r.text
    return r


def test_right_code_sets_cookie_and_me_returns_member(client):
    r = join(client, "theo")
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "secure" not in header
    me = client.get("/me").json()
    assert me == {"member_key": "theo", "name": "Theo Marlowe", "title": "VP Product",
                  "role": "product", "is_admin": False, "day": 9}


def test_cookie_is_secure_when_https(client, monkeypatch):
    monkeypatch.setenv("COX_HTTPS", "1")
    assert "secure" in join(client, "rina").headers["set-cookie"].lower()


def test_wrong_code_is_401_and_me_needs_a_session(client):
    assert client.post("/join", json={"code": "nope"}).status_code == 401
    assert client.get("/me").status_code == 401


def test_leave_ends_the_session(client):
    join(client, "rina")
    client.post("/leave")
    assert client.get("/me").status_code == 401


def test_fifty_first_wrong_code_is_429(client):
    for _ in range(50):
        assert client.post("/join", json={"code": "bad"}).status_code == 401
    assert client.post("/join", json={"code": "bad"}).status_code == 429


def test_admin_reset_clears_the_join_lockout(client):
    join(client, "admin")
    other = TestClient(client.app)
    for _ in range(50):
        other.post("/join", json={"code": "bad"})
    assert other.post("/join", json={"code": CODES["theo"]}).status_code == 429
    assert client.post("/admin/reset").status_code == 200
    assert other.post("/join", json={"code": CODES["theo"]}).status_code == 200


def test_codes_and_tokens_are_stored_only_as_hashes(client, app_env):
    join(client, "peter")
    token = client.cookies.get("cox_session")
    engine = get_engine(f"sqlite:///{app_env / 'state.db'}")
    with engine.connect() as conn:
        members = conn.execute(select(t.members)).mappings().all()
        sessions = conn.execute(select(t.sessions)).mappings().all()
    stored = " ".join(str(v) for row in members + sessions for v in row.values())
    assert CODES["peter"] not in stored and token not in stored
    assert {m["key"]: m["code_hash"] for m in members}["peter"] == _h(CODES["peter"])
    assert sessions[0]["token_hash"] == hashlib.sha256(token.encode()).hexdigest()


def test_a_session_older_than_seven_days_is_rejected_and_deleted(client, app_env):
    from datetime import datetime, timedelta, timezone

    join(client, "theo")
    assert client.get("/me").status_code == 200
    engine = get_engine(f"sqlite:///{app_env / 'state.db'}")
    with engine.begin() as conn:
        conn.execute(t.sessions.update().values(
            created_at=datetime.now(timezone.utc) - timedelta(days=7, minutes=1)))
    assert client.get("/me").status_code == 401
    with engine.connect() as conn:
        assert conn.execute(select(t.sessions)).first() is None


def test_admin_login_is_not_a_member(client):
    join(client, "admin")
    me = client.get("/me").json()
    assert me["is_admin"] is True and me["role"] == "admin" and me["member_key"] == "admin"


def test_day_range_and_any_member_may_set_it(client):
    assert client.post("/day", json={"day": 12}).status_code == 401
    join(client, "dalia")
    assert client.post("/day", json={"day": 31}).status_code == 422
    assert client.post("/day", json={"day": 0}).status_code == 422
    assert client.post("/day", json={"day": 13}).status_code == 200
    assert client.get("/me").json()["day"] == 13


def test_setting_the_day_posts_a_system_line_to_the_team_room(client):
    join(client, "dalia")
    assert client.post("/day", json={"day": 13}).status_code == 200
    msgs = client.get("/rooms/team/messages").json()["messages"]
    lines = [m for m in msgs if m["kind"] == "system"]
    assert [m["body"] for m in lines] == ["Story day set to Nov 13 by Dalia Okafor"]
    assert lines[0]["day"] == 13 and lines[0]["hidden"] is False
    # Moving back before that day hides the line, like any later message.
    client.post("/day", json={"day": 9})
    msgs = client.get("/rooms/team/messages").json()["messages"]
    assert [m["body"] for m in msgs if m["kind"] == "system"] == ["Story day set to Nov 9 by Dalia Okafor"]


def test_reset_is_admin_only_and_restores_everything(client, app_env):
    join(client, "theo")  # first request creates and seeds the database
    engine = get_engine(f"sqlite:///{app_env / 'state.db'}")
    with engine.begin() as conn:
        conn.execute(t.collections.update().values(level="off"))
        conn.execute(t.messages.insert().values(
            room="team", author="rina", kind="chat", body="hi", day=9))
    client.post("/day", json={"day": 20})
    assert client.post("/admin/reset").status_code == 403
    client.post("/leave")
    join(client, "admin")
    assert client.post("/admin/reset").status_code == 200
    with engine.connect() as conn:
        assert conn.execute(select(t.messages)).first() is None
        rows = conn.execute(select(t.collections)).mappings().all()
    assert rows and all(r["level"] == r["starting_level"] for r in rows)
    assert client.get("/me").json()["day"] == 9


def test_seed_is_idempotent_and_keeps_changed_levels(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 's.db'}")
    from app.ingestion.refoldly_loader import load_collections
    cols = load_collections(DATA_DIR)
    repo.init_db(engine)
    repo.seed(engine, cols)
    with engine.begin() as conn:
        conn.execute(t.collections.update().where(
            t.collections.c.id == cols[0]["id"]).values(level="team"))
    repo.set_day(engine, 17)
    repo.seed(engine, cols)
    with engine.connect() as conn:
        level = conn.execute(select(t.collections.c.level).where(
            t.collections.c.id == cols[0]["id"])).scalar()
        n_members = conn.execute(text("select count(*) from members")).scalar()
        n_cols = conn.execute(text("select count(*) from collections")).scalar()
        rooms = {r[0] for r in conn.execute(text("select id from rooms"))}
    assert level == "team" and repo.get_day(engine) == 17
    assert n_members == 5 and n_cols == len(cols)
    assert rooms == {"team"} | {f"personal:{k}" for k in
                                ["rina", "theo", "ishan", "dalia", "peter"]}


def test_state_survives_recreating_the_engine(tmp_path):
    url = f"sqlite:///{tmp_path / 'p.db'}"
    from app.ingestion.refoldly_loader import load_collections
    engine = get_engine(url)
    repo.init_db(engine)
    repo.seed(engine, load_collections(DATA_DIR))
    repo.set_day(engine, 21)
    engine.dispose()
    again = get_engine(url)
    assert repo.get_day(again) == 21
    assert repo.get_member(again, "ishan")["role"] == "tech"


def test_app_engine_is_race_free_on_cold_start(app_env):
    import threading
    from app.store import db
    engines, errors = [], []
    barrier = threading.Barrier(8)

    def go():
        try:
            barrier.wait()
            engines.append(db.app_engine())
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=go) for _ in range(8)]
    [th.start() for th in threads]
    [th.join() for th in threads]
    assert not errors and len({id(e) for e in engines}) == 1


def test_seed_tolerates_a_row_added_by_another_worker(tmp_path):
    from app.ingestion.refoldly_loader import load_collections
    engine = get_engine(f"sqlite:///{tmp_path / 'd.db'}")
    cols = load_collections(DATA_DIR)
    repo.init_db(engine)
    with engine.begin() as conn:
        conn.execute(repo.insert(conn, t.collections).values(
            id=cols[0]["id"], owner=cols[0]["owner"], name="x",
            starting_level="private", level="team"))
        conn.execute(repo.insert(conn, t.collections).values(
            id=cols[0]["id"], owner=cols[0]["owner"], name="x",
            starting_level="private", level="off"))
    repo.seed(engine, cols)
    with engine.connect() as conn:
        level = conn.execute(select(t.collections.c.level).where(
            t.collections.c.id == cols[0]["id"])).scalar()
    assert level == "team"


def test_schema_pages_are_off(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_make_codes_never_overwrites_a_file(tmp_path, capsys):
    from tools import make_codes
    target = tmp_path / "hashes.env"
    assert make_codes.main([str(target)]) == 0
    assert target.read_text().startswith("COX_CODE_HASHES=")
    capsys.readouterr()
    target.write_text("KEEP=me\n")
    assert make_codes.main([str(target)]) == 1
    assert target.read_text() == "KEEP=me\n"
    out = capsys.readouterr().out
    assert "Refusing to overwrite" in out
    assert "COX_CODE_HASHES" not in out and "Join codes" not in out


def test_postgres_engines_are_safe_behind_a_pooler():
    from app.store.db import engine_options

    pg = engine_options("postgresql+psycopg://u:p@host/db?sslmode=require")
    assert pg["connect_args"] == {"prepare_threshold": None}
    assert pg["pool_recycle"] == 300
    assert engine_options("sqlite:///x.db") == {}
