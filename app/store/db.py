"""Engine creation. SQLite locally and in tests, Postgres (psycopg 3) when hosted."""

import os
import threading
from pathlib import Path

from sqlalchemy import Engine, create_engine

from app.config import storage_root


def database_url() -> str:
    url = os.getenv("COX_DATABASE_URL", "").strip()
    if not url:
        folder = storage_root()
        folder.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{Path(folder) / 'state.db'}"
    # Hosts hand out "postgres://" or "postgresql://"; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def engine_options(url: str) -> dict:
    """Postgres needs two settings to run behind a pooler such as Neon's (PgBouncer).

    prepare_threshold=None: PgBouncer in transaction mode hands each transaction to any
    server connection, so psycopg's automatic server-side prepared statements can fail.
    pool_recycle: Neon suspends idle compute, so don't hold a connection for long.
    """
    if url.startswith("postgresql"):
        return {"connect_args": {"prepare_threshold": None}, "pool_recycle": 300}
    return {}


def get_engine(url: str | None = None) -> Engine:
    url = url or database_url()
    return create_engine(url, pool_pre_ping=True,
                         hide_parameters=True,    # DB errors must not log bound values (message text)
                         **engine_options(url))


_ready: dict[str, Engine] = {}
_lock = threading.Lock()


def app_engine() -> Engine:
    """The shared engine for the running app, created, tabled and seeded once per URL."""
    from app.store.repo import ensure_ready

    url = database_url()
    engine = _ready.get(url)
    if engine is None:
        with _lock:
            engine = _ready.get(url)
            if engine is None:
                engine = get_engine(url)
                try:
                    ensure_ready(engine)
                except Exception:
                    engine.dispose()
                    raise
                _ready[url] = engine
    return engine
