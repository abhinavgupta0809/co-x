"""Reads and writes for the shared app state. SQLAlchemy Core, no ORM."""

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import Engine, delete, inspect, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.store import schema as t

DEFAULT_DAY = 9
FIRST_DAY, LAST_DAY = 1, 30

MEMBERS = [
    ("rina", "Rina Castellan", "CEO", "ceo"),
    ("theo", "Theo Marlowe", "VP Product", "product"),
    ("ishan", "Ishan Veras", "VP Tech", "tech"),
    ("dalia", "Dalia Okafor", "VP Marketing", "marketing"),
    ("peter", "Peter Lindqvist", "VP Data and Finance", "finance"),
]
ADMIN_KEY = "admin"
SEEN_PREFIX = "finder_seen:"   # finder state keys, cleared by reset
DATA_LAYOUT_PREFIX = "data_layout:"   # Data tab layout per member, cleared by reset
BREAK_DASH_PREFIX = "break_dash:"     # break dashboard per break start day, cleared by reset


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def iso_utc(moment) -> str | None:
    """ISO 8601 with an explicit +00:00. SQLite hands back naive datetimes that
    were stored as UTC, so without this a browser would read them as local time."""
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.isoformat()


def code_hashes() -> dict[str, str]:
    """Parse COX_CODE_HASHES ("key:sha256hex,key:sha256hex") into {key: hash}."""
    out = {}
    for pair in os.getenv("COX_CODE_HASHES", "").split(","):
        key, _, digest = pair.strip().partition(":")
        if key and digest:
            out[key] = digest.lower()
    return out


def insert(conn, table):
    """INSERT that skips a row another worker already added (keeps the existing row)."""
    maker = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    return maker(table).on_conflict_do_nothing()


def init_db(engine: Engine) -> None:
    try:
        t.metadata.create_all(engine)
    except Exception:
        # Another worker may have created a table between the check and the create.
        t.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine: Engine) -> None:
    """create_all never alters a table, so a database made before chat gets
    chat's nullable columns here."""
    have_tables = set(inspect(engine).get_table_names())
    for table in (t.messages, t.pins):
        if table.name not in have_tables:
            continue
        have = {c["name"] for c in inspect(engine).get_columns(table.name)}
        for column in table.columns:
            if column.name in have or not column.nullable:
                continue
            kind = column.type.compile(engine.dialect)
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}"))


def _demo_data_dir() -> Path:
    return Path(os.getenv("COX_DEMO_DATA", "demo_data/refoldly"))


def seed(engine: Engine, collections: list[dict]) -> None:
    """Insert what's missing. Never overwrites levels, day or web switches."""
    hashes = code_hashes()
    with engine.begin() as conn:
        have = {r.key for r in conn.execute(select(t.members.c.key))}
        for key, name, title, role in MEMBERS:
            if key not in have:
                conn.execute(insert(conn, t.members).values(
                    key=key, name=name, title=title, role=role, code_hash=hashes.get(key)))
            elif key in hashes:
                conn.execute(update(t.members).where(t.members.c.key == key)
                             .values(code_hash=hashes[key]))

        have = {r.id for r in conn.execute(select(t.collections.c.id))}
        for c in collections:
            if c["id"] not in have:
                conn.execute(insert(conn, t.collections).values(
                    id=c["id"], owner=c["owner"], name=c["name"],
                    starting_level=c["starting_level"], level=c["starting_level"]))

        have = {r.id for r in conn.execute(select(t.rooms.c.id))}
        wanted = [("team", "team", None)] + [
            (f"personal:{k}", "personal", k) for k, *_ in MEMBERS]
        for room_id, kind, owner in wanted:
            if room_id not in have:
                conn.execute(insert(conn, t.rooms).values(
                    id=room_id, kind=kind, owner=owner, web_on=False))

        if conn.execute(select(t.state.c.key).where(t.state.c.key == "day")).first() is None:
            conn.execute(insert(conn, t.state).values(key="day", value=str(DEFAULT_DAY)))
        if conn.execute(select(t.state.c.key).where(t.state.c.key == "msg_rev")).first() is None:
            conn.execute(insert(conn, t.state).values(key="msg_rev", value="0"))
        if conn.execute(select(t.state.c.key).where(t.state.c.key == "reset_gen")).first() is None:
            conn.execute(insert(conn, t.state).values(key="reset_gen", value="0"))


def ensure_ready(engine: Engine) -> None:
    from app.ingestion.refoldly_loader import load_collections

    init_db(engine)
    seed(engine, load_collections(_demo_data_dir()))


def reset(engine: Engine) -> None:
    """Back to the opening state: starting levels, day 9, no messages, pins,
    lineage, usage, activity, finder memory, Data tab layouts or break dashboards. Sessions stay, and so does the message cursor
    (msg_rev), so a polling browser still sees what's posted next. reset_gen
    goes up by one: it's part of every room's scope_key, so a browser that is
    already open sees the key change and reads its room again from the start."""
    with engine.begin() as conn:
        for table in (t.message_collections, t.message_parents, t.pins, t.messages, t.usage,
                      t.activity):
            conn.execute(delete(table))
        conn.execute(delete(t.state).where(t.state.c.key.like(SEEN_PREFIX + "%")))
        conn.execute(delete(t.state).where(t.state.c.key.like(DATA_LAYOUT_PREFIX + "%")))
        conn.execute(delete(t.state).where(t.state.c.key.like(BREAK_DASH_PREFIX + "%")))
        conn.execute(update(t.collections).values(level=t.collections.c.starting_level))
        conn.execute(update(t.rooms).values(web_on=False))
        conn.execute(update(t.state).where(t.state.c.key == "day").values(value=str(DEFAULT_DAY)))
        gen = conn.execute(select(t.state.c.value).where(t.state.c.key == "reset_gen")).scalar()
        conn.execute(delete(t.state).where(t.state.c.key == "reset_gen"))
        conn.execute(insert(conn, t.state).values(key="reset_gen", value=str(int(gen or 0) + 1)))


def get_reset_gen(engine: Engine) -> int:
    with engine.connect() as conn:
        value = conn.execute(select(t.state.c.value).where(t.state.c.key == "reset_gen")).scalar()
    return int(value) if value is not None else 0


def get_day(engine: Engine) -> int:
    with engine.connect() as conn:
        value = conn.execute(select(t.state.c.value).where(t.state.c.key == "day")).scalar()
    return int(value) if value is not None else DEFAULT_DAY


def set_day(engine: Engine, day: int) -> None:
    with engine.begin() as conn:
        conn.execute(update(t.state).where(t.state.c.key == "day").values(value=str(day)))


def get_state(engine: Engine, key: str) -> str | None:
    with engine.connect() as conn:
        return conn.execute(select(t.state.c.value).where(t.state.c.key == key)).scalar()


def put_state(engine: Engine, key: str, value: str) -> None:
    with engine.begin() as conn:
        conn.execute(delete(t.state).where(t.state.c.key == key))
        conn.execute(insert(conn, t.state).values(key=key, value=value))


def put_state_unless_reset(engine: Engine, key: str, value: str, reset_gen: int) -> bool:
    """put_state, but only if no admin reset happened since `reset_gen` was read.
    Returns False (and writes nothing) after a reset."""
    with engine.begin() as conn:
        now = conn.execute(select(t.state.c.value).where(t.state.c.key == "reset_gen")).scalar()
        if int(now or 0) != reset_gen:
            return False
        conn.execute(delete(t.state).where(t.state.c.key == key))
        conn.execute(insert(conn, t.state).values(key=key, value=value))
    return True


def get_member(engine: Engine, key: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(t.members).where(t.members.c.key == key)).mappings().first()
    return dict(row) if row else None


def create_session(engine: Engine, token_hash: str, member_key: str, is_admin: bool) -> None:
    with engine.begin() as conn:
        conn.execute(t.sessions.insert().values(
            token_hash=token_hash, member_key=member_key, is_admin=is_admin))


def find_session(engine: Engine, token_hash: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(t.sessions).where(
            t.sessions.c.token_hash == token_hash)).mappings().first()
    return dict(row) if row else None


SESSION_DAYS = 7


def session_expired(row: dict) -> bool:
    created = row["created_at"]
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created > timedelta(days=SESSION_DAYS)


def delete_session(engine: Engine, token_hash: str) -> None:
    with engine.begin() as conn:
        conn.execute(delete(t.sessions).where(t.sessions.c.token_hash == token_hash))


def list_collections(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(t.collections).order_by(t.collections.c.id)).mappings().all()
    return [dict(row) for row in rows]


def get_collection(engine: Engine, collection_id: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(t.collections).where(
            t.collections.c.id == collection_id)).mappings().first()
    return dict(row) if row else None


def set_level(engine: Engine, collection_id: str, level: str) -> None:
    with engine.begin() as conn:
        conn.execute(update(t.collections).where(t.collections.c.id == collection_id)
                     .values(level=level))


def log_activity(engine: Engine, member_key: str, action: str, detail: dict) -> None:
    """detail is stored as JSON. Its "room" decides who may read the entry."""
    with engine.begin() as conn:
        conn.execute(t.activity.insert().values(
            member_key=member_key, action=action, detail=json.dumps(detail)))


def list_activity(engine: Engine) -> list[dict]:
    """Every entry, newest first, with detail parsed back into a dict."""
    with engine.connect() as conn:
        rows = conn.execute(select(t.activity).order_by(t.activity.c.id.desc())).mappings().all()
    return [{**row, "detail": json.loads(row["detail"]) if row["detail"] else {}} for row in rows]
