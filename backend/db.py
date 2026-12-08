"""SQLite 初始化与连接。每个连接启用外键；时间戳为 UTC 毫秒。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    root_path   TEXT NOT NULL UNIQUE,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS threads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id),
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id   INTEGER NOT NULL REFERENCES threads(id),
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content     TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id),
    kind        TEXT NOT NULL CHECK (kind IN ('task', 'focus', 'decision', 'report_preference')),
    item_key    TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    UNIQUE (project_id, kind, item_key)
);

CREATE TABLE IF NOT EXISTS memory_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id          TEXT NOT NULL UNIQUE,
    project_id          INTEGER REFERENCES projects(id),
    source              TEXT NOT NULL CHECK (source IN ('chat', 'panel')),
    source_message_id   INTEGER UNIQUE REFERENCES messages(id),
    reply_to_event_id   INTEGER REFERENCES memory_events(id),
    status              TEXT NOT NULL CHECK (status IN
        ('pending', 'applied', 'noop', 'needs_clarification', 'resolved', 'conflict')),
    request_json        TEXT NOT NULL,
    result_json         TEXT,
    created_at          INTEGER NOT NULL,
    handled_at          INTEGER
);

CREATE TABLE IF NOT EXISTS memory_versions (
    item_id     INTEGER NOT NULL REFERENCES memory_items(id),
    version     INTEGER NOT NULL,
    event_id    INTEGER NOT NULL REFERENCES memory_events(id),
    value_json  TEXT NOT NULL,
    valid_from  INTEGER NOT NULL,
    valid_to    INTEGER,
    is_archived INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (item_id, version),
    UNIQUE (event_id, item_id)
);

CREATE TABLE IF NOT EXISTS report_runs (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id       TEXT NOT NULL UNIQUE,
    project_id       INTEGER NOT NULL REFERENCES projects(id),
    start_date       TEXT NOT NULL,
    end_date         TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    steps_json       TEXT NOT NULL DEFAULT '[]',
    source_refs_json TEXT,
    result_path      TEXT,
    error_code       TEXT,
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS memory_one_current_version
    ON memory_versions (item_id) WHERE valid_to IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS memory_personal_item_key
    ON memory_items (kind, item_key) WHERE project_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_threads_project ON threads (project_id);
CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages (thread_id);
CREATE INDEX IF NOT EXISTS idx_memory_items_project ON memory_items (project_id);
CREATE INDEX IF NOT EXISTS idx_versions_item ON memory_versions (item_id, version);
CREATE INDEX IF NOT EXISTS idx_events_project ON memory_events (project_id);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None,
                           check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db(db_path: str | Path) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
    finally:
        conn.close()
