"""SQLite schema and low-level connection helpers."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS executions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (execution_id) REFERENCES executions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id INTEGER NOT NULL,
    step_number INTEGER NOT NULL,
    thought TEXT,
    action_type TEXT NOT NULL,
    action_payload TEXT NOT NULL,
    observation TEXT,
    screenshot_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (execution_id) REFERENCES executions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id INTEGER NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (execution_id) REFERENCES executions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_actions_execution_id ON actions(execution_id);
CREATE INDEX IF NOT EXISTS idx_logs_execution_id ON logs(execution_id);
CREATE INDEX IF NOT EXISTS idx_prompts_execution_id ON prompts(execution_id);
"""


def connect(database_path: Path) -> sqlite3.Connection:
    """Return a row-oriented SQLite connection."""

    conn = sqlite3.connect(database_path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    _set_best_effort_pragmas(conn)
    return conn


def initialize_database(database_path: Path) -> None:
    """Create the database and tables if they do not exist."""

    database_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _initialize_database_once(database_path)
    except sqlite3.OperationalError as exc:
        if "disk I/O error" not in str(exc) or not repair_database_files(database_path):
            raise
        _initialize_database_once(database_path)


def _initialize_database_once(database_path: Path) -> None:
    """Run schema creation once."""

    with connect(database_path) as conn:
        _set_best_effort_pragmas(conn)
        conn.executescript(SCHEMA)


def _set_best_effort_pragmas(conn: sqlite3.Connection) -> None:
    """Apply local-database pragmas without failing startup on synced folders."""

    for statement in (
        "PRAGMA journal_mode=OFF;",
        "PRAGMA synchronous=OFF;",
        "PRAGMA temp_store=MEMORY;",
        "PRAGMA foreign_keys=ON;",
    ):
        try:
            conn.execute(statement)
        except sqlite3.OperationalError:
            # Windows sync/antivirus tools can reject journal changes. The next
            # operation will raise if the connection is truly unusable.
            pass


def repair_database_files(database_path: Path) -> bool:
    """Back up broken SQLite files so the app can recreate a clean database."""

    try:
        backup_dir = database_path.parent / "broken_db_backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for path in (
            database_path,
            database_path.with_name(f"{database_path.name}-journal"),
            database_path.with_name(f"{database_path.name}-wal"),
            database_path.with_name(f"{database_path.name}-shm"),
        ):
            if path.exists():
                path.replace(backup_dir / f"{path.name}.{timestamp}.bak")
        return True
    except OSError:
        return False
