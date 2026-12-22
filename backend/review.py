"""审核队列：不确定/敏感/全人工模式候选待审；批准走同一记忆/画像服务；拒绝防复活。"""
from __future__ import annotations

import hashlib
import uuid

from . import memory_service as ms
from . import profile
from .errors import ServiceError


def suppression_key(payload: dict) -> str:
    basis = {k: payload.get(k) for k in
             ("type", "kind", "dimension", "item_key", "claim_key", "value", "text")}
    return hashlib.sha1(ms.jdumps(basis).encode("utf-8")).hexdigest()


def is_suppressed(conn, payload: dict, project_id: int | None = None) -> bool:
    key = suppression_key(payload)
    if payload.get("scope") == "project":
        return conn.execute(
            "SELECT 1 FROM memory_review WHERE suppression_key=? AND status='rejected' "
            "AND project_id IS ? LIMIT 1", (key, project_id)).fetchone() is not None
    return conn.execute(
        "SELECT 1 FROM memory_review WHERE suppression_key=? AND status='rejected' LIMIT 1",
        (key,)).fetchone() is not None


def enqueue(conn, turn_id, project_id, payload: dict, evidence: list, reason: str) -> int:
    payload_json, evidence_json = ms.jdumps(payload), ms.jdumps(evidence)
    if turn_id is not None:
        existing = conn.execute(
            """SELECT id FROM memory_review WHERE turn_id=? AND project_id IS ?
                 AND payload_json=? AND evidence_json=? ORDER BY id LIMIT 1""",
            (turn_id, project_id, payload_json, evidence_json),
        ).fetchone()
        if existing:
            return existing["id"]
    cur = conn.execute(
        """INSERT INTO memory_review(turn_id, project_id, payload_json, evidence_json,
               pending_reason, suppression_key, status, created_at)
           VALUES(?,?,?,?,?,?, 'pending', ?)""",
        (turn_id, project_id, payload_json, evidence_json, reason,
         suppression_key(payload), ms.now_ms()))
    return cur.lastrowid


def _public(row) -> dict:
    record = dict(row)
    record["payload"] = ms.jloads(record["payload_json"])
    record["evidence"] = ms.jloads(record["evidence_json"])
    return record


def _matches_scope(record, scope, project_id):
    if scope is None:
        return True
    if scope not in ("project", "personal"):
        raise ServiceError("validation_error", "审核范围不合法")
    actual = record["payload"].get("scope")
    if scope == "personal":
        return actual == "personal"
    return actual in (None, "", "project") and project_id is not None and record["project_id"] == project_id


def get_review(conn, review_id: int, *, scope=None, project_id=None) -> dict:
    row = conn.execute("SELECT * FROM memory_review WHERE id=?", (review_id,)).fetchone()
    record = _public(row) if row else None
    if not record or not _matches_scope(record, scope, project_id):
        raise ServiceError("not_found", "当前范围内没有这条审核建议", 404)
    return record


def list_review(conn, status: str = "pending", *, scope=None, project_id=None) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM memory_review WHERE status=? ORDER BY id DESC", (status,)).fetchall()
    return [record for row in rows if _matches_scope(record := _public(row), scope, project_id)]


def pending_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM memory_review WHERE status='pending'").fetchone()["c"]


def decide(conn, review_id: int, action: str, edits: dict | None = None,
           *, scope=None, project_id=None) -> dict:
    row = get_review(conn, review_id, scope=scope, project_id=project_id)
    if row["status"] != "pending":
        raise ServiceError("invalid_state", "该审核项已处理", 409)
    if action == "reject":
        conn.execute(
            "UPDATE memory_review SET status='rejected', reviewed_at=? WHERE id=?",
            (ms.now_ms(), review_id))
        return {"status": "rejected"}
    if action not in ("approve", "edit"):
        raise ServiceError("validation_error", "未知审核动作")
    payload = dict(row["payload"])
    if payload.get("scope") not in ("project", "personal"):
        raise ServiceError("validation_error", "这条建议缺少保存范围，请从原会话重新提取")
    if action == "edit" and edits:
        for field in ("text", "aliases", "value") if payload.get("type") == "profile" else ("value",):
            if field in edits:
                payload[field] = edits[field]
    turn = conn.execute("SELECT * FROM turns WHERE id=?", (row["turn_id"],)).fetchone() \
        if row["turn_id"] else None
    thread_id = turn["thread_id"] if turn else None
    evidence = row["evidence"] or []
    message_id = evidence[0].get("message_id") if evidence and isinstance(evidence[0], dict) else None
    if thread_id is None and message_id:
        try:
            thread_id = ms.get_message(conn, message_id)["thread_id"]
        except ServiceError:
            thread_id = None
    if payload.get("type") == "profile":
        res = profile.apply_claim(conn, payload, source_kind="review", source_ref=review_id,
                                  thread_id=thread_id, message_id=message_id,
                                  project_id=row["project_id"])
        ref = f"profile:{res['claim_id']}"
    else:
        ev_cur = conn.execute(
            """INSERT INTO memory_events(request_id, project_id, source, status, request_json,
                   created_at) VALUES(?,?,?,?,?,?)""",
            (f"review-{review_id}-{uuid.uuid4()}", row["project_id"], "panel", "pending",
             ms.jdumps({"review_id": review_id, "payload": payload}), ms.now_ms()))
        event_id = ev_cur.lastrowid
        change = {k: v for k, v in payload.items() if k != "type"}
        try:
            res = ms.commit_changes(conn, event_id, row["project_id"], [change],
                                    reply_text="审核批准写入。")
        except ServiceError:
            conn.execute("DELETE FROM memory_events WHERE id=? AND status='pending'", (event_id,))
            raise
        if res["status"] == "conflict":
            raise ServiceError("version_conflict", "关联记忆已有更新，请核对后再批准", 409)
        ref = f"event:{event_id}"
    conn.execute(
        "UPDATE memory_review SET status=?, result_ref=?, reviewed_at=? WHERE id=?",
        ("edited" if action == "edit" else "approved", ref, ms.now_ms(), review_id))
    return {"status": "approved" if action == "approve" else "edited", "result_ref": ref,
            "commit": res, "thread_id": thread_id}
