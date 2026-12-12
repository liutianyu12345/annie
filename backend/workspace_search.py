"""工作区只读检索。一个会话返回一条结果，定位到最近一次命中。"""
from __future__ import annotations

import sqlite3


def _snippet(text: str, q: str, radius: int = 22) -> str:
    pos = text.lower().find(q.lower())
    start = max(0, pos - radius)
    end = (pos + len(q) + radius) if pos >= 0 else radius * 2
    excerpt = text[start:end].replace("\n", " ").replace("\r", " ")
    return ("…" if start else "") + excerpt + ("…" if end < len(text) else "")


def search_workspace(conn: sqlite3.Connection, q: str, limit: int = 20,
                     project_id: int | None = None) -> dict:
    q = q.strip()
    result = {"query": q, "projects": [], "threads": []}
    if not q:
        return result

    # instr 按字面量查找，文件名中的 % 和 _ 也可直接搜索。
    params = {"q": q, "pid": project_id, "limit": max(1, min(limit, 50))}
    result["projects"] = [dict(row) for row in conn.execute("""
        SELECT id, name FROM projects
        WHERE deleted_at IS NULL AND (:pid IS NULL OR id = :pid)
          AND instr(lower(name), lower(:q)) > 0
        ORDER BY name, id LIMIT :limit
    """, params)]

    # 利用 messages(thread_id) 反向查找，每个会话仅取一条正文，避免逐结果补查。
    rows = conn.execute("""
        SELECT t.id, t.project_id, t.title, p.name AS project_name,
               (SELECT content FROM messages WHERE thread_id = t.id
                ORDER BY id LIMIT 1) AS preview,
               hit.id AS message_id, hit.content AS matched
        FROM threads t JOIN projects p ON p.id = t.project_id
        LEFT JOIN messages hit ON hit.id = (
            SELECT m.id FROM messages m WHERE m.thread_id = t.id
              AND instr(lower(m.content), lower(:q)) > 0
            ORDER BY m.id DESC LIMIT 1
        )
        WHERE p.deleted_at IS NULL AND t.deleted_at IS NULL
          AND (:pid IS NULL OR t.project_id = :pid)
          AND (hit.id IS NOT NULL OR instr(lower(t.title), lower(:q)) > 0)
        ORDER BY t.id DESC LIMIT :limit
    """, params)
    for row in rows:
        item = dict(row)
        item["snippet"] = _snippet(item.pop("matched") or item["preview"] or "", q)
        result["threads"].append(item)
    return result
