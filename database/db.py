"""Opening the SQLite database and creating its tables."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from config import settings

# Bump this and add a step in _MIGRATIONS whenever the schema changes, so
# existing databases are upgraded instead of wiped.
SCHEMA_VERSION = 2

_MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE IF NOT EXISTS projects (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        topic            TEXT    NOT NULL,
        input_type       TEXT    NOT NULL,
        duration_seconds INTEGER NOT NULL CHECK (duration_seconds IN (30, 60, 90)),
        notes            TEXT,
        status           TEXT    NOT NULL DEFAULT 'draft',
        created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        updated_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );

    CREATE TABLE IF NOT EXISTS workflow_steps (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        stage       TEXT    NOT NULL,
        position    INTEGER NOT NULL,
        status      TEXT    NOT NULL DEFAULT 'pending',
        message     TEXT,
        updated_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        UNIQUE (project_id, stage)
    );

    CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at);
    """,
    2: """
    CREATE TABLE IF NOT EXISTS research_reports (
        project_id         INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
        research_json      TEXT NOT NULL,
        fact_check_json    TEXT NOT NULL,
        overall_verdict    TEXT NOT NULL,
        overall_confidence TEXT NOT NULL,
        can_proceed        INTEGER NOT NULL,
        created_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,
}


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a connection, creating the file and tables if needed."""
    path = Path(db_path) if db_path else settings.database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version in range(current + 1, SCHEMA_VERSION + 1):
        conn.executescript(_MIGRATIONS[version])
        conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
