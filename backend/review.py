"""审核队列：不确定/敏感/全人工模式候选待审；批准走同一记忆/画像服务；拒绝防复活。"""
from __future__ import annotations

import hashlib

from . import memory_service as ms
from . import profile
from .errors import ServiceError


def suppression_key(payload: dict) -> str:
    basis = {k: payload.get(k) for k in
             ("type", "kind", "dimension", "item_key", "claim_key", "value", "text")}
    return hashlib.sha1(ms.jdumps(basis).encode("utf-8")).hexdigest()


def is_suppressed(conn, payload: dict) -> bool:
    key = suppression_key(payload)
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


def list_review(conn, status: str = "pending") -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM memory_review WHERE status=? ORDER BY id DESC", (status,)).fetchall()
    return [{**dict(r), "payload": ms.jloads(r["payload_json"]),
             "evidence": ms.jloads(r["evidence_json"])} for r in rows]


def pending_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM memory_review WHERE status='pending'").fetchone()["c"]


def decide(conn, review_id: int, action: str, edits: dict | None = None) -> dict:
    row = conn.execute("SELECT * FROM memory_review WHERE id=?", (review_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "审核项不存在", 404)
    if row["status"] != "pending":
        raise ServiceError("invalid_state", "该审核项已处理", 409)
    if action == "reject":
        conn.execute(
            "UPDATE memory_review SET status='rejected', reviewed_at=? WHERE id=?",
            (ms.now_ms(), review_id))
        return {"status": "rejected"}
    if action not in ("approve", "edit"):
        raise ServiceError("validation_error", "未知审核动作")
    payload = edits if action == "edit" and edits else ms.jloads(row["payload_json"])
    turn = conn.execute("SELECT * FROM turns WHERE id=?", (row["turn_id"],)).fetchone() \
        if row["turn_id"] else None
    thread_id = turn["thread_id"] if turn else None
    evidence = ms.jloads(row["evidence_json"]) or []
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
            (f"review-{review_id}", row["project_id"], "panel", "pending",
             ms.jdumps({"review_id": review_id, "payload": payload}), ms.now_ms()))
        event_id = ev_cur.lastrowid
        change = {k: v for k, v in payload.items() if k != "type"}
        res = ms.commit_changes(conn, event_id, row["project_id"], [change],
                                reply_text="审核批准写入。")
        ref = f"event:{event_id}"
    conn.execute(
        "UPDATE memory_review SET status=?, result_ref=?, reviewed_at=? WHERE id=?",
        ("edited" if action == "edit" else "approved", ref, ms.now_ms(), review_id))
    return {"status": "approved" if action == "approve" else "edited", "result_ref": ref,
            "commit": res, "thread_id": thread_id}
