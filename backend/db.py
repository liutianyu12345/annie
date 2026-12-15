"""SQLite 初始化与连接。每个连接启用外键；时间戳为 UTC 毫秒。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    root_path   TEXT NOT NULL UNIQUE,
    created_at  INTEGER NOT NULL,
    deleted_at  INTEGER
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
    title            TEXT,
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

CREATE TABLE IF NOT EXISTS memory_relations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    scope      TEXT NOT NULL CHECK (scope IN ('project', 'personal')),
    project_id INTEGER,
    left_type  TEXT NOT NULL,
    left_id    INTEGER NOT NULL,
    right_type TEXT NOT NULL,
    right_id   INTEGER NOT NULL,
    note       TEXT,
    request_id TEXT,
    created_at INTEGER NOT NULL,
    removed_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS memory_relation_unique
    ON memory_relations (scope, IFNULL(project_id, -1), left_type, left_id,
                         right_type, right_id)
    WHERE removed_at IS NULL;
"""

# V2 增量表（turns / 审核 / 画像 / 计量），见 docs/V2记忆模型计量升级实施文档.md
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id        INTEGER NOT NULL REFERENCES threads(id),
    request_id       TEXT NOT NULL,
    reply_message_id INTEGER,
    event_id         INTEGER REFERENCES memory_events(id),
    status           TEXT NOT NULL CHECK (status IN ('replied', 'judging', 'judged', 'failed')),
    thinking_level   TEXT,
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_review (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id         INTEGER REFERENCES turns(id),
    project_id      INTEGER,
    payload_json    TEXT NOT NULL,
    evidence_json   TEXT NOT NULL DEFAULT '[]',
    pending_reason  TEXT NOT NULL,
    suppression_key TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'edited')),
    result_ref      TEXT,
    created_at      INTEGER NOT NULL,
    reviewed_at     INTEGER
);

CREATE TABLE IF NOT EXISTS profile_claims (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    scope               TEXT NOT NULL CHECK (scope IN ('personal', 'project')),
    scope_ref           TEXT NOT NULL DEFAULT '',
    dimension           TEXT NOT NULL CHECK (dimension IN
        ('preference', 'habit', 'goal', 'fact', 'experience')),
    claim_key           TEXT NOT NULL,
    text                TEXT NOT NULL,
    value_json          TEXT NOT NULL DEFAULT 'null',
    aliases_json        TEXT NOT NULL DEFAULT '[]',
    status              TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'archived')),
    protected           INTEGER NOT NULL DEFAULT 0,
    superseded_by       INTEGER,
    effective_frequency INTEGER NOT NULL DEFAULT 0,
    created_at          INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS profile_current_slot
    ON profile_claims (scope, scope_ref, dimension, claim_key) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS profile_versions (
    claim_id    INTEGER NOT NULL REFERENCES profile_claims(id),
    version     INTEGER NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('judge', 'review', 'panel')),
    source_ref  INTEGER,
    value_json  TEXT NOT NULL,
    valid_from  INTEGER NOT NULL,
    valid_to    INTEGER,
    PRIMARY KEY (claim_id, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS profile_one_current
    ON profile_versions (claim_id) WHERE valid_to IS NULL;

CREATE TABLE IF NOT EXISTS profile_evidence (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id   INTEGER NOT NULL REFERENCES profile_claims(id),
    message_id INTEGER REFERENCES messages(id),
    quote      TEXT NOT NULL,
    qualified  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS profile_reinforcements (
    claim_id  INTEGER NOT NULL REFERENCES profile_claims(id),
    thread_id INTEGER NOT NULL REFERENCES threads(id),
    PRIMARY KEY (claim_id, thread_id)
);

CREATE TABLE IF NOT EXISTS model_calls (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER,
    thread_id         INTEGER,
    run_id            INTEGER,
    role              TEXT NOT NULL,
    provider_id       TEXT,
    model             TEXT,
    input_tokens      INTEGER NOT NULL DEFAULT 0,
    output_tokens     INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    cached_tokens     INTEGER,
    cache_write_tokens INTEGER,
    prompt_cache_hit_tokens  INTEGER,
    prompt_cache_miss_tokens INTEGER,
    reasoning_tokens  INTEGER,
    cache_status      TEXT,
    thinking_level    TEXT,
    seconds           REAL NOT NULL DEFAULT 0,
    usage_reported    INTEGER NOT NULL DEFAULT 0,
    error_code        TEXT,
    created_at        INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_turns_thread ON turns (thread_id);
CREATE INDEX IF NOT EXISTS idx_review_status ON memory_review (status);
CREATE INDEX IF NOT EXISTS idx_calls_turn ON model_calls (turn_id);
CREATE INDEX IF NOT EXISTS idx_calls_thread ON model_calls (thread_id);
CREATE INDEX IF NOT EXISTS idx_calls_created ON model_calls (created_at);

CREATE TABLE IF NOT EXISTS memory_analysis_jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scope       TEXT NOT NULL CHECK (scope IN ('project', 'all')),
    scope_ref   INTEGER,
    status      TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    total       INTEGER NOT NULL DEFAULT 0,
    processed   INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    error_code  TEXT,
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_analysis_marks (
    message_id  INTEGER NOT NULL REFERENCES messages(id),
    scope       TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('done', 'failed')),
    result_json TEXT,
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (message_id, scope)
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS profile_search USING fts5(
    claim_id UNINDEXED, terms, tokenize='unicode61'
);
"""


def fts5_available(conn) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts_probe USING fts5(x)")
        conn.execute("DROP TABLE _fts_probe")
        return True
    except sqlite3.OperationalError:
        return False


def _ensure_columns(conn, table: str, columns: dict[str, str]) -> None:
    existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def connect(db_path: str | Path) -> sqlite3.Connection:
    # FastAPI 的同步接口会跨线程共用连接。并发读取同一条缓存语句时，
    # Python 3.13 的 sqlite3 可能漏读或返回错误的行，导致已有事件被误判为不存在。
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None,
                           check_same_thread=False, cached_statements=0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db(db_path: str | Path) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # V2 迁移：已有旧库且无 storage_version 时先备份并验证（仿 slothy 存储核验）
    if path.exists() and path.stat().st_size > 0:
        probe = connect(path)
        try:
            has_meta = probe.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='app_meta'"
            ).fetchone()
            ver = None
            if has_meta:
                row = probe.execute(
                    "SELECT value FROM app_meta WHERE key='storage_version'").fetchone()
                ver = row["value"] if row else None
            if ver is None:
                backup = path.with_name(path.name + ".backup-v1")
                if not backup.exists():
                    import shutil
                    shutil.copy2(path, backup)
                    if not backup.exists() or backup.stat().st_size == 0:
                        raise RuntimeError("迁移备份失败，拒绝升级")
        finally:
            probe.close()
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.executescript(SCHEMA_V2)
        if fts5_available(conn):
            conn.executescript(FTS_SCHEMA)
        # 会话级回复模型 / 软删除 / 流式轮次字段（幂等迁移）
        _ensure_columns(conn, "threads", {
            "reply_provider_id": "TEXT",
            "reply_model_id": "TEXT",
            "deleted_at": "INTEGER",
            "title": "TEXT",
        })
        _ensure_columns(conn, "projects", {"deleted_at": "INTEGER"})
        _ensure_columns(conn, "turns", {
            "attempt_id": "TEXT",
            "stop_reason": "TEXT",
            "receipts_json": "TEXT",
            "thinking_level": "TEXT",
        })
        _ensure_columns(conn, "model_calls", {
            "prompt_cache_hit_tokens": "INTEGER",
            "prompt_cache_miss_tokens": "INTEGER",
            "reasoning_tokens": "INTEGER",
            "cache_status": "TEXT",
            "thinking_level": "TEXT",
        })
        _ensure_columns(conn, "report_runs", {"title": "TEXT"})
        # 分析标记按 (message_id, scope) 复合主键；旧表单主键需要重建
        pk_cols = [r[1] for r in conn.execute("PRAGMA table_info(memory_analysis_marks)")
                   if r[5]]
        if len(pk_cols) == 1:
            conn.execute("ALTER TABLE memory_analysis_marks RENAME TO _marks_old")
            conn.execute("""CREATE TABLE memory_analysis_marks (
                message_id INTEGER NOT NULL REFERENCES messages(id),
                scope TEXT NOT NULL, status TEXT NOT NULL
                    CHECK (status IN ('done','failed')),
                result_json TEXT, updated_at INTEGER NOT NULL,
                PRIMARY KEY (message_id, scope))""")
            conn.execute("""INSERT INTO memory_analysis_marks
                (message_id, scope, status, result_json, updated_at)
                SELECT message_id, scope, status, result_json, updated_at
                FROM _marks_old""")
            conn.execute("DROP TABLE _marks_old")
        conn.execute(
            "INSERT INTO app_meta(key, value) VALUES('storage_version', '2') "
            "ON CONFLICT(key) DO UPDATE SET value='2'")
    finally:
        conn.close()
