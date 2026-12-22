"""记忆学习与重新分析：按项目/全库分批处理历史用户消息，复用 judge 分流与审核。

幂等：memory_analysis_marks 按消息记录处理结果；重复触发或重启只补未完成部分。
"""
from __future__ import annotations

import json

from pydantic import ValidationError

from . import memory_service as ms
from . import profile, review
from .errors import ServiceError
from .schemas import JudgeOutput

ANALYSIS_SYSTEM = """你是安妮 ANNIE 的记忆分析器，正在回看历史对话，只输出 JSON：
{"updates": [...], "profile_claims": [...], "clarifications": []}
updates 用于项目记忆（任务/优先事项/决定/周报偏好），profile_claims 用于个人画像
（preference/habit/goal/fact/experience）。evidence 必须逐字来自用户消息。
只提取用户明确表达且长期有效的内容；临时设想、疑问、假设不提取。没有内容时输出空数组。"""


def create_job(conn, scope: str, project_id: int | None) -> dict:
    if scope == "project":
        ms.get_project(conn, project_id)
    cur = conn.execute(
        """INSERT INTO memory_analysis_jobs(scope, scope_ref, status, created_at, updated_at)
           VALUES(?,?,?,?,?)""",
        (scope, project_id, "queued", ms.now_ms(), ms.now_ms()))
    return get_job(conn, cur.lastrowid)


def get_job(conn, job_id: int) -> dict:
    row = conn.execute("SELECT * FROM memory_analysis_jobs WHERE id=?",
                       (job_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "分析任务不存在", 404)
    return dict(row)


def latest_job(conn, project_id: int | None, scope: str) -> dict:
    row = conn.execute(
        """SELECT * FROM memory_analysis_jobs WHERE scope=? AND
           (? IS NULL OR scope_ref=?) ORDER BY id DESC LIMIT 1""",
        (scope, project_id, project_id)).fetchone()
    counts = learning_counts(conn, project_id, scope)
    return {"job": dict(row) if row else None, "counts": counts}


def learning_counts(conn, project_id: int | None, scope: str) -> dict:
    if scope == "project":
        thread_filter = "th.project_id=?" if project_id is not None else "1=1"
        args = (project_id,) if project_id is not None else ()
        turns = conn.execute(
            f"""SELECT COUNT(*) total,
                       SUM(CASE WHEN t.status='judged' THEN 1 ELSE 0 END) done,
                       SUM(CASE WHEN t.status='judging' THEN 1 ELSE 0 END) running,
                       SUM(CASE WHEN t.status='failed' THEN 1 ELSE 0 END) failed
                FROM turns t JOIN threads th ON th.id=t.thread_id
                WHERE {thread_filter} AND th.deleted_at IS NULL""", args).fetchone()
        marks = conn.execute(
            """SELECT COUNT(*) total,
                      SUM(CASE WHEN m.status='done' THEN 1 ELSE 0 END) done,
                      SUM(CASE WHEN m.status='failed' THEN 1 ELSE 0 END) failed
               FROM memory_analysis_marks m JOIN messages msg ON msg.id=m.message_id
               JOIN threads th ON th.id=msg.thread_id
               WHERE m.scope='project' AND ? IS NOT NULL AND th.project_id=?""",
            (project_id, project_id)).fetchone() if project_id is not None else \
            {"total": 0, "done": 0, "failed": 0}
    else:
        turns = conn.execute(
            """SELECT COUNT(*) total,
                      SUM(CASE WHEN t.status='judged' THEN 1 ELSE 0 END) done,
                      SUM(CASE WHEN t.status='judging' THEN 1 ELSE 0 END) running,
                      SUM(CASE WHEN t.status='failed' THEN 1 ELSE 0 END) failed
               FROM turns t JOIN threads th ON th.id=t.thread_id
               WHERE th.deleted_at IS NULL""").fetchone()
        marks = conn.execute(
            """SELECT COUNT(*) total,
                      SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) done,
                      SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) failed
               FROM memory_analysis_marks WHERE scope='all'""").fetchone()
    done = (turns["done"] or 0) + (marks["done"] or 0)
    failed = (turns["failed"] or 0) + (marks["failed"] or 0)
    running = turns["running"] or 0
    if scope == "project":
        total_msgs = conn.execute(
            """SELECT COUNT(*) c FROM messages m JOIN threads th ON th.id=m.thread_id
               WHERE m.role='user' AND th.deleted_at IS NULL AND th.project_id=?""",
            (project_id,)).fetchone()["c"] if project_id is not None else 0
    else:
        total_msgs = conn.execute(
            """SELECT COUNT(*) c FROM messages m JOIN threads th ON th.id=m.thread_id
               WHERE m.role='user' AND th.deleted_at IS NULL""").fetchone()["c"]
    pending = max(0, total_msgs - done - failed)
    return {"analyzed": done, "running": running, "failed": failed,
            "pending": pending, "messages_total": total_msgs,
            "review_pending": review.pending_count(conn)}


def _target_messages(conn, scope: str, project_id: int | None) -> list[dict]:
    sql = """SELECT m.id, m.thread_id, m.content, th.project_id
             FROM messages m JOIN threads th ON th.id=m.thread_id
             LEFT JOIN memory_events ev ON ev.source_message_id=m.id
             WHERE m.role='user' AND th.deleted_at IS NULL
               AND COALESCE(json_extract(ev.request_json, '$.skip_memory'), 0) = 0"""
    args: tuple = ()
    if scope == "project":
        sql += " AND th.project_id=?"
        args = (project_id,)
    sql += " ORDER BY m.id"
    return [dict(r) for r in conn.execute(sql, args)]


async def run_job(app, job_id: int) -> None:
    conn = app.state.conn
    bus = app.state.bus
    job = get_job(conn, job_id)
    scope = job["scope"]
    project_id = job["scope_ref"]
    conn.execute("UPDATE memory_analysis_jobs SET status='running', updated_at=?, "
                 "error_code=NULL WHERE id=?", (ms.now_ms(), job_id))
    bus.publish("analysis", {"type": "analysis", "job_id": job_id, "status": "running"})
    messages = _target_messages(conn, scope, project_id)
    conn.execute("UPDATE memory_analysis_jobs SET total=? WHERE id=?",
                 (len(messages), job_id))
    client = app.state.registry.client_for("judge")
    processed = failed = 0
    try:
        for msg in messages:
            mark = conn.execute(
                "SELECT * FROM memory_analysis_marks WHERE message_id=? AND scope=?",
                (msg["id"], scope)).fetchone()
            if mark and mark["status"] == "done":
                processed += 1
                continue
            try:
                await _process_message(app, client, job, msg)
                _mark(conn, msg["id"], scope, "done")
                processed += 1
            except (ServiceError, ValidationError) as exc:
                _mark(conn, msg["id"], scope, "failed", str(exc))
                failed += 1
            conn.execute(
                "UPDATE memory_analysis_jobs SET processed=?, failed=?, updated_at=? "
                "WHERE id=?", (processed, failed, ms.now_ms(), job_id))
            bus.publish("analysis", {"type": "analysis", "job_id": job_id,
                                     "processed": processed, "failed": failed,
                                     "total": len(messages)})
        conn.execute(
            "UPDATE memory_analysis_jobs SET status=?, processed=?, failed=?, updated_at=? "
            "WHERE id=?", ("done" if failed == 0 else "failed", processed, failed,
                           ms.now_ms(), job_id))
    except Exception as exc:
        conn.execute(
            "UPDATE memory_analysis_jobs SET status='failed', error_code=?, updated_at=? "
            "WHERE id=?", (type(exc).__name__, ms.now_ms(), job_id))
    bus.publish("analysis", {"type": "analysis", "job_id": job_id,
                             "status": get_job(conn, job_id)["status"],
                             "processed": processed, "failed": failed})


def _mark(conn, message_id: int, scope: str, status: str, detail: str = ""):
    conn.execute(
        """INSERT INTO memory_analysis_marks(message_id, scope, status, result_json, updated_at)
           VALUES(?,?,?,?,?)
           ON CONFLICT(message_id, scope) DO UPDATE SET scope=excluded.scope, status=excluded.status,
             result_json=excluded.result_json, updated_at=excluded.updated_at""",
        (message_id, scope, status, ms.jdumps({"detail": detail} if detail else {}),
         ms.now_ms()))


async def _process_message(app, client, job: dict, msg: dict) -> None:
    conn = app.state.conn
    scope = job["scope"]
    project_id = msg["project_id"]
    content = msg["content"]
    mem = ms.list_memories(conn, project_id)
    claims = profile.list_claims(conn, project_id) if scope == "all" else []
    payload = {"user_message": content, "current_memories": mem["items"],
               "profile_injected": claims[:20], "scope": scope}
    raw = await client.complete_json(ANALYSIS_SYSTEM, json.dumps(payload, ensure_ascii=False),
                                     task_id=f"analysis:{job['id']}:{msg['id']}",
                                     meta={"role": "judge", "thread_id": msg["thread_id"]})
    out = JudgeOutput.model_validate(raw)
    content_norm = "".join((content or "").split())
    if scope == "project":
        changes = []
        for u in out.updates:
            if not u.evidence or "".join(u.evidence.split()) not in content_norm:
                continue
            payload_u = {"type": "project", "kind": u.kind, "item_id": u.item_id,
                         "item_key": u.item_key, "value": u.value, "scope": u.scope}
            if u.confidence != "high" or u.sensitive:
                review.enqueue(conn, None, project_id, payload_u,
                               [{"message_id": msg["id"], "quote": u.evidence}],
                               "低置信" if u.confidence != "high" else "敏感候选")
                continue
            changes.append({"kind": u.kind, "item_id": u.item_id,
                            "item_key": u.item_key, "value": u.value,
                            "scope": u.scope, "evidence": u.evidence})
        if changes:
            existing = conn.execute(
                "SELECT * FROM memory_events WHERE source_message_id=?",
                (msg["id"],)).fetchone()
            if existing is not None and existing["status"] != "pending":
                return  # 已有终态提取，跳过
            if existing is not None:
                event_id = existing["id"]
            else:
                ev = conn.execute(
                    """INSERT INTO memory_events(request_id, project_id, source,
                           source_message_id, status, request_json, created_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (f"analysis-{job['id']}-{msg['id']}", project_id, "chat",
                     msg["id"], "pending", ms.jdumps({"content": content}), ms.now_ms()))
                event_id = ev.lastrowid
            try:
                ms.commit_changes(conn, event_id, project_id, changes)
            except ServiceError:
                conn.execute("UPDATE memory_events SET status='pending' WHERE id=?",
                             (event_id,))
        return
    for c in out.profile_claims:
        if not c.evidence or "".join(c.evidence.split()) not in content_norm:
            continue
        payload_c = {"type": "profile", "dimension": c.dimension,
                     "claim_key": c.claim_key, "text": c.text, "value": c.value,
                     "aliases": c.aliases, "scope": c.scope}
        if c.confidence != "high" or c.sensitive:
            review.enqueue(conn, None, project_id, payload_c,
                           [{"message_id": msg["id"], "quote": c.evidence}],
                           "低置信" if c.confidence != "high" else "敏感候选")
            continue
        profile.apply_claim(conn, {**payload_c, "evidence": c.evidence},
                            source_kind="judge", source_ref=job["id"],
                            thread_id=msg["thread_id"], message_id=msg["id"],
                            project_id=project_id)
