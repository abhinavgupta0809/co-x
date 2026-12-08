# using FTS5, built-in search feature in SQLite.

import sqlite3
import json
import re
from pathlib import Path

from app.config import storage_root
from app.ingestion.models import Document


def db_path() -> Path:
    return storage_root() / "keyword_search.db"


def get_connection():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path)

    return connection


def build_keyword_index(documents: list[Document]):
    """
    Build a full-text search index from document chunks.

    This REPLACES the keyword index: the table is dropped and rebuilt, so it
    holds exactly these chunks. The vector store only upserts, so a caller
    that needs both stores to match must reset the vector collection too
    (see vector_store.reset_collection).
    """

    connection = get_connection()

    cursor = connection.cursor()

    # Rebuild the table from scratch for this dataset. Dropping it (rather
    # than deleting rows) also upgrades an index built before the access
    # columns existed.
    cursor.execute("DROP TABLE IF EXISTS chunks_fts")

    # collection_id and day are stored but not searched: they filter rows
    # inside the query, before LIMIT.
    cursor.execute("""
        CREATE VIRTUAL TABLE chunks_fts
        USING fts5(
            id UNINDEXED,
            text,
            source UNINDEXED,
            metadata UNINDEXED,
            collection_id UNINDEXED,
            day UNINDEXED
        )
    """)

    # Insert documents
    for document in documents:

        metadata = document.metadata.copy()

        metadata["author"] = document.author
        metadata["timestamp"] = document.timestamp
        metadata["source_type"] = document.source_type

        cursor.execute(
            """
            INSERT INTO chunks_fts
            (id, text, source, metadata, collection_id, day)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                document.id,
                document.text,
                document.source,
                json.dumps(metadata),
                document.metadata["collection_id"],
                int(document.metadata["day"]),
            ),
        )

    connection.commit()
    connection.close()

    print(f"Keyword index built with {len(documents)} chunks.")


def row_count() -> int:
    """Chunks in the keyword index (0 if there is none yet)."""

    if not db_path().exists():
        return 0

    connection = get_connection()

    try:
        return connection.execute("SELECT count(*) FROM chunks_fts").fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        connection.close()


def match_expression(query: str) -> str | None:
    """FTS5 MATCH text for a question: each word quoted, joined with OR.

    Quoting makes every word a plain string, so quotes, operators (AND, OR,
    NOT, NEAR), column filters and wildcards in a question are never parsed
    as FTS syntax. None when the question has no words.
    """

    words = re.findall(r"\w+", query.lower())

    if not words:
        return None

    # \w never matches a double quote, so a word can't break out of its quotes.
    return " OR ".join(f'"{word}"' for word in words)


def keyword_search(
    query: str,
    scope,
    top_k: int = 5,
) -> list[dict]:
    """
    Search chunks using SQLite full-text search, among the chunks the scope
    may read only. The scope filter is in the WHERE, before LIMIT.
    """

    search_query = match_expression(query)

    if search_query is None or not scope.collection_ids or not db_path().exists():
        return []

    collection_ids = sorted(scope.collection_ids)
    placeholders = ", ".join("?" for _ in collection_ids)

    connection = get_connection()

    try:
        cursor = connection.execute(
            f"""
            SELECT
                id,
                text,
                source,
                metadata,
                bm25(chunks_fts) AS score
            FROM chunks_fts
            WHERE chunks_fts MATCH ?
              AND collection_id IN ({placeholders})
              AND day <= ?
            ORDER BY score
            LIMIT ?
            """,
            (search_query, *collection_ids, int(scope.day), top_k),
        )
        rows = cursor.fetchall()
    except sqlite3.OperationalError as error:
        # An index built before the access columns existed can't be scoped,
        # so it reads as empty until the next ingest. A database that is
        # locked or busy (a rebuild is running) also reads as empty. Any other
        # error (an FTS syntax error would mean the quoting is broken) is raised.
        message = str(error)
        if not (message.startswith(("no such table", "no such column"))
                or "locked" in message or "busy" in message):
            raise
        rows = []
    finally:
        connection.close()

    results = []

    for row in rows:

        results.append({
            "id": row[0],
            "text": row[1],
            "metadata": {
                **json.loads(row[3]),
                "source": row[2],
            },
            "keyword_score": row[4],
        })

    return results
