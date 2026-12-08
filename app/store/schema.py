"""Tables for the shared app state."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, MetaData, String, Table, Text,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


metadata = MetaData()

ROLES = ("ceo", "product", "tech", "marketing", "finance")
LEVELS = ("off", "private", "team")

members = Table(
    "members", metadata,
    Column("key", String(32), primary_key=True),
    Column("name", String(80), nullable=False),
    Column("title", String(80), nullable=False),
    Column("role", String(16), nullable=False),
    Column("code_hash", String(64), nullable=True),
)

sessions = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("member_key", String(32), nullable=False),
    Column("is_admin", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=_now),
)

collections = Table(
    "collections", metadata,
    Column("id", String(64), primary_key=True),
    Column("owner", String(32), ForeignKey("members.key"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("starting_level", String(8), nullable=False),
    Column("level", String(8), nullable=False),
)

rooms = Table(
    "rooms", metadata,
    Column("id", String(64), primary_key=True),
    Column("kind", String(16), nullable=False),
    Column("owner", String(32), nullable=True),
    Column("web_on", Boolean, nullable=False, default=False),
)

messages = Table(
    "messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("room", String(64), ForeignKey("rooms.id"), nullable=False),
    Column("author", String(32), nullable=False),  # member key or "cox"
    Column("kind", String(16), nullable=False),     # person | cox | share
    Column("body", Text, nullable=False),
    # done | pending | error | discarded | deleted
    Column("status", String(16), nullable=False, default="done"),
    Column("day", Integer, nullable=False),          # story day it was posted on
    Column("created_at", DateTime(timezone=True), nullable=False, default=_now),
    # Added by chat. Nullable so an older database gains them with ALTER TABLE.
    Column("asker", String(32), nullable=True),      # cox: whose question, whose scope
    Column("question", Text, nullable=True),         # cox: the question, kept for Retry
    Column("reply_to", Integer, nullable=True),      # cox: the person's message
    Column("shared_from", Integer, nullable=True),   # share: the personal answer
    Column("payload", Text, nullable=True),          # cox: JSON citations and context used
    Column("rev", Integer, nullable=True),           # bumped on every write; ?after= cursor
)

message_collections = Table(
    "message_collections", metadata,
    Column("message_id", Integer, ForeignKey("messages.id"), primary_key=True),
    Column("collection_id", String(64), primary_key=True),
)

message_parents = Table(
    "message_parents", metadata,
    Column("message_id", Integer, ForeignKey("messages.id"), primary_key=True),
    Column("parent_id", Integer, ForeignKey("messages.id"), primary_key=True),
)

pins = Table(
    "pins", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("message_id", Integer, ForeignKey("messages.id"), nullable=False),
    Column("room", String(64), nullable=False),
    Column("member_key", String(32), nullable=False),
    Column("kind", String(16), nullable=False),     # decision | fact | open
    Column("created_at", DateTime(timezone=True), nullable=False, default=_now),
    Column("day", Integer, nullable=True),           # story day it was pinned on
)

activity = Table(
    "activity", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("member_key", String(32), nullable=False),
    Column("action", String(40), nullable=False),
    Column("detail", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, default=_now),
)

usage = Table(
    "usage", metadata,
    Column("member_key", String(32), primary_key=True),
    Column("day", Integer, primary_key=True),
    Column("answers", Integer, nullable=False, default=0),
    Column("web_calls", Integer, nullable=False, default=0),
)

state = Table(
    "state", metadata,
    Column("key", String(32), primary_key=True),
    Column("value", Text, nullable=False),
)
