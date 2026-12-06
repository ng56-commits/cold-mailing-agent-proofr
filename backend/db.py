"""SQLite helper for opening data/startups.db and returning rows as dicts."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "startups.db"


def get_connection() -> sqlite3.Connection:
    """Open a read/write SQLite connection with Row factory enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_tables() -> None:
    """Create runtime-only tables if missing (preserved across build_db.py reruns)."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS startup_embeddings (
                startup_id INTEGER PRIMARY KEY,
                vector TEXT NOT NULL,
                FOREIGN KEY (startup_id) REFERENCES startups(id)
            )
            """
        )
        conn.commit()


def save_current_profile(data_json: str) -> None:
    """Store the single active user profile (id=1) in the profiles table."""
    ensure_tables()
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO profiles (id, data, created_at) VALUES (1, ?, ?)",
            (data_json, now),
        )
        conn.commit()


def load_current_profile() -> str | None:
    """Return the JSON string of the current profile, or None if not set."""
    ensure_tables()
    row = query_one("SELECT data FROM profiles ORDER BY id DESC LIMIT 1")
    return row["data"] if row is not None else None


def query_all(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Execute a SELECT query and return all rows as plain dicts."""
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def query_one(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    """Execute a SELECT query and return the first row as a dict, or None."""
    with get_connection() as conn:
        row = conn.execute(sql, params).fetchone()
    return dict(row) if row is not None else None
