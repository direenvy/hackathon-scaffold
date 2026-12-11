"""SQLite, deliberately plain.

No ORM. For a three-hour build an ORM costs you more in setup and surprise than
it saves in typing, and `sqlite3` ships with Python so there is nothing to
install. If the project outgrows this you will know, and it will not be today.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

APP_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = APP_DIR / "schema.sql"

# Overridable so the tests can point at a throwaway file.
DB_PATH = os.environ.get("DB_PATH", str(APP_DIR.parent / "data.db"))


def now() -> str:
    """UTC, ISO-8601, seconds precision. One format everywhere, so sorting a
    text column is the same as sorting by time."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    # Off by default in SQLite, which surprises people.
    conn.execute("pragma foreign_keys = on")
    return conn


@contextmanager
def session(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on error, **close either way**.

    Use this, not `with connect()`. A bare `with sqlite3.connect(...)` commits
    the transaction but does not close the connection - a wart in the standard
    library that bites hardest on Windows, where the open handle keeps a lock
    on the file and anything that tries to delete it gets a PermissionError.
    That is exactly how this was found: the tests could not clear their own
    database between runs.
    """
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    """Idempotent: the schema is all `if not exists`, so this is safe to call on
    every startup and in every test."""
    with session(db_path) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def record_event(conn: sqlite3.Connection, item_id: int, kind: str, actor: str,
                 detail: str | None = None) -> None:
    conn.execute(
        "insert into item_event (item_id, at, kind, actor, detail)"
        " values (?, ?, ?, ?, ?)",
        (item_id, now(), kind, actor, detail),
    )
