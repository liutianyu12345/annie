"""本地 HTTP 接口：V1/V2 保留＋修复文档新增（会话模型、软删除、流式与停止、回执、设置、分析）。"""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from . import analysis, graph, memory_service as ms, profile, review
from .agents import run_chat
from .errors import ServiceError
from .schemas import ChatRequest, MemoryPatch, ProjectCreate

router = APIRouter()

SETTINGS_DEFAULTS = {
    "review_mode": "auto", "extraction_mode": "async", "streaming": "on",
    "send_key": "enter", "follow_new_replies": True, "restore_last_session": True,
    "show_usage": True, "nickname": "", "tone": "natural",
    "verbosity": "adaptive", "auto_learn": True, "use_profile": True,
}
ENUMS = {
    "review_mode": ("auto", "manual"),
    "extraction_mode": ("async", "sync_fallback"),
    "streaming": ("on", "off"),
    "send_key": ("enter", "ctrl_enter"),
    "tone": ("natural", "relaxed", "professional"),
    "verbosity": ("adaptive", "concise", "detailed"),
}
BOOL_FIELDS = ("follow_new_replies", "restore_last_session", "show_usage",
               "auto_learn", "use_profile")


def _resolve_thinking_level(request: Request, requested: str | None) -> str | None:
    eff = request.app.state.registry.effective()
    cap = eff.get("thinking") or {}
    levels = cap.get("supported_levels") or []
    if requested:
        if requested not in levels:
            raise ServiceError("thinking_unsupported",
                               "当前模型不支持所选思考档位，请重新选择", 400)
        return requested
    return cap.get("default") if levels else None


def _conn(request: Request):
    return request.app.state.conn


def _event_public(ev: dict) -> dict:
    return {k: ev[k] for k in ("id", "request_id", "project_id", "source",
                               "source_message_id", "reply_to_event_id",
                               "status", "created_at", "handled_at")}


def _thread_public(request: Request, thread: dict) -> dict:
    eff = request.app.state.registry.effective_for_thread(thread)
    return {
        **{k: v for k, v in thread.items() if k != "deleted_at"},
        "title": thread.get("title") or thread.get("preview") or
                 f"会话 #{thread['id']}",
        "model_override": ({"provider_id": thread.get("reply_provider_id"),
                            "model_id": thread.get("reply_model_id")}
                           if thread.get("reply_provider_id") else None),
        "effective_model": eff,
    }


def _turn_public(turn: dict) -> dict:
    return {"id": turn["id"], "thread_id": turn["thread_id"],
            "request_id": turn["request_id"], "reply_message_id": turn["reply_message_id"],
            "event_id": turn["event_id"], "status": turn["status"],
            "attempt_id": turn.get("attempt_id"), "stop_reason": turn.get("stop_reason"),
            "thinking_level": turn.get("thinking_level"),
            "receipts": ms.jloads(turn.get("receipts_json")) or [],
            "usage": None, "created_at": turn["created_at"], "updated_at": turn["updated_at"]}


@router.get("/api/health")
def health():
    return {"ok": True, "app": "ANNIE"}


# ---------- 项目 ----------

@router.get("/api/projects")
def get_projects(request: Request):
    return {"projects": ms.list_projects(_conn(request))}


@router.delete("/api/projects/{project_id}", status_code=204)
def delete_project(request: Request, project_id: int):
    ms.delete_project(_conn(request), project_id)
    return JSONResponse(status_code=204, content=None)


@router.post("/api/projects", status_code=201)
def post_project(request: Request, body: ProjectCreate):
    return ms.create_project(_conn(request), body.name, body.root_path)


# ---------- 会话 ----------

@router.get("/api/projects/{project_id}/threads")
def get_threads(request: Request, project_id: int):
    conn = _conn(request)
    rows = ms.list_threads(conn, project_id)
    return {"threads": [_thread_public(request, t) for t in rows]}


@router.post("/api/projects/{project_id}/threads", status_code=201)
def post_thread(request: Request, project_id: int, body: dict | None = None):
    body = body or {}
    pid = body.get("reply_provider_id")
    mid = body.get("reply_model_id")
    if (pid and not mid) or (mid and not pid):
        raise ServiceError("validation_error", "会话模型需同时提供 provider_id 与 model_id")
    if pid:
        _validate_thread_model(request, pid, mid)
    thread = ms.create_thread(_conn(request), project_id, pid, mid)
    return _thread_public(request, thread)


def _validate_thread_model(request: Request, provider_id: str, model_id: str) -> None:
    store = request.app.state.store
    try:
        p = store.get(provider_id)
    except ServiceError:
        raise ServiceError("invalid_model", f"服务商不存在：{provider_id}", 400)
    if not p.get("enabled", True):
        raise ServiceError("invalid_model", "该服务商已禁用", 400)
    if not p.get("key_enc"):
        raise ServiceError("invalid_model", "该服务商未配置密钥", 400)
    from .providers import TEMPLATES
    known = TEMPLATES.get(p.get("template") or "", {}).get("models", [])
    if model_id not in [m["id"] for m in p["models"]] and model_id not in known:
        raise ServiceError("invalid_model", "模型不在该服务商目录中", 400)


@router.patch("/api/threads/{thread_id}/model")
def patch_thread_model(request: Request, thread_id: int, body: dict | None = None):
    conn = _conn(request)
    thread = ms.get_thread(conn, thread_id)
    override = (body or {}).get("model_override")
    if override is None:
        thread = ms.set_thread_model(conn, thread_id, None, None)
    else:
        pid = override.get("provider_id")
        mid = override.get("model_id")
        if not (pid and mid):
            raise ServiceError("validation_error", "model_override 需要 provider_id 与 model_id")
        _validate_thread_model(request, pid, mid)
        thread = ms.set_thread_model(conn, thread_id, pid, mid)
    return _thread_public(request, thread)


@router.patch("/api/threads/{thread_id}")
def patch_thread(request: Request, thread_id: int, body: dict | None = None):
    conn = _conn(request)
    ms.get_thread(conn, thread_id)
    thread = ms.set_thread_title(conn, thread_id, (body or {}).get("title"))
    thread = dict(conn.execute(
        """SELECT t.*, (SELECT content FROM messages m WHERE m.thread_id=t.id
                        ORDER BY id ASC LIMIT 1) AS preview
           FROM threads t WHERE t.id=?""", (thread_id,)).fetchone())
    return _thread_public(request, thread)


@router.delete("/api/threads/{thread_id}", status_code=204)
def delete_thread(request: Request, thread_id: int):
    conn = _conn(request)
    ms.get_thread_any(conn, thread_id)
    ms.delete_thread(conn, thread_id)
    return JSONResponse(status_code=204, content=None)


# ---------- 聊天 ----------

@router.get("/api/threads/{thread_id}/messages")
def get_messages(request: Request, thread_id: int):
    conn = _conn(request)
    ms.get_thread(conn, thread_id)  # 已删除会话 404
    messages = ms.list_messages(conn, thread_id)
    events = []
    for ev in ms.list_thread_events(conn, thread_id):
        pub = _event_public(ev)
        pub["result"] = ms.jloads(ev["result_json"])
        events.append(pub)
    turns = [dict(r) for r in conn.execute(
        "SELECT * FROM turns WHERE thread_id=? ORDER BY id", (thread_id,))]
    out_turns = []
    for t in turns:
        pub = _turn_public(t)
        pub["usage"] = request.app.state.metering.turn_usage(t["id"])
        out_turns.append(pub)
    return {"thread": _thread_public(request, ms.get_thread(conn, thread_id)),
            "messages": messages, "events": events, "turns": out_turns,
            "stats": request.app.state.metering.stats(thread_id)}


async def _run_turn(app, thread_id: int, turn_id: int, attempt_id: str):
    """后台执行一轮：回复（流式可选）→ 落库 → 调度 judge。"""
    conn = app.state.conn
    bus = app.state.bus
    key = f"thread-{thread_id}"
    turn = dict(conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone() or {})
    if not turn:
        return
    ev = ms.get_event(conn, turn["event_id"])
    thread = dict(conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone())
    recv = {"event": ev, "message_id": ev["source_message_id"]}
    settings = app.state.store.data
    streaming = settings.get("streaming", "on") == "on"
    active = {"attempt_id": attempt_id, "seq": 0, "partial": ""}
    app.state.active_replies[turn_id] = active

    async def on_delta(delta: str):
        active["partial"] += delta
        active["seq"] += 1
        bus.publish(key, {"type": "delta", "turn_id": turn_id,
                          "attempt_id": attempt_id, "seq": active["seq"],
                          "text": delta})

    try:
        client = app.state.registry.client_for_thread(thread)
        out = await run_chat(app.state.chat_graph, thread, recv, turn_id,
                             reply_client=client,
                             on_delta=on_delta if streaming else None,
                             meta={"role": "reply", "turn_id": turn_id,
                                   "thread_id": thread_id,
                                   "thinking_level": turn.get("thinking_level")},
                             thinking_level=turn.get("thinking_level"))
    except asyncio.CancelledError:
        _persist_stopped(conn, turn_id, thread_id, active.get("partial", ""))
        bus.publish(key, {"type": "stopped", "turn_id": turn_id,
                          "attempt_id": attempt_id})
        raise
    except Exception as exc:  # 任何未预期错误都收敛轮次，避免永远停在 judging
        ms.fail_chat_turn(conn, turn_id, exc if isinstance(exc, ServiceError)
                          else ServiceError("internal_error", str(exc)))
        bus.publish(key, {"type": "reply_failed", "turn_id": turn_id,
                          "error": {"code": "internal_error", "message": str(exc)}})
        return
    finally:
        app.state.active_replies.pop(turn_id, None)

    if out.get("error"):
        err = out["error"]
        exc = ServiceError(err.get("code", "invalid_output"),
                           err.get("message", "回复失败"),
                           retryable=bool(err.get("retryable", True)))
        ms.fail_chat_turn(conn, turn_id, exc)
        bus.publish(key, {"type": "reply_failed", "turn_id": turn_id,
                          "error": err})
        return
    amid = out.get("assistant_message_id")
    bus.publish(key, {"type": "replied", "turn_id": turn_id, "message_id": amid})
    if not settings.get("auto_learn", True):
        _finalize_auto_learn_off(conn, turn_id, ev)
        bus.publish(key, {"type": "judged", "turn_id": turn_id, "applied": 0,
                          "review_pending": review.pending_count(conn),
                          "auto_learn_disabled": True})
        return
    res = app.state.scheduler(turn_id)
    if hasattr(res, "__await__"):
        await res


def _persist_stopped(conn, turn_id: int, thread_id: int, partial: str) -> None:
    now = ms.now_ms()
    with ms.transaction(conn):
        turn = conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
        if not turn or turn["reply_message_id"]:
            return
        text = partial or "（已停止生成）"
        am = ms.add_message(conn, thread_id, "assistant", text)
        conn.execute("UPDATE turns SET reply_message_id=?, updated_at=? WHERE id=?",
                     (am["id"], now, turn_id))


def _finalize_auto_learn_off(conn, turn_id: int, ev: dict) -> None:
    result = ms.jloads(ev["result_json"]) or {}
    result.update({"status": "noop", "applied": [], "noop": [],
                   "clarification": None, "auto_learn_disabled": True,
                   "receipts": [{"type": "noop", "reason": "auto_learn_disabled",
                                 "text": "已关闭自动学习"}]})
    conn.execute("UPDATE memory_events SET status='noop', result_json=?, handled_at=? "
                 "WHERE id=?", (ms.jdumps(result), ms.now_ms(), ev["id"]))
    conn.execute("UPDATE turns SET status='judged', receipts_json=?, updated_at=? "
                 "WHERE id=?", (ms.jdumps(result["receipts"]), ms.now_ms(), turn_id))


@router.post("/api/threads/{thread_id}/messages")
async def post_message(request: Request, thread_id: int, body: ChatRequest):
    app = request.app
    conn = app.state.conn
    thread = ms.get_thread(conn, thread_id)  # 已删除 404
    try:
        app.state.registry.client_for_thread(thread)
    except ServiceError as e:
        if e.code == "model_invalid":
            raise
        raise
    thinking_level = _resolve_thinking_level(request, body.thinking_level)
    recv = ms.receive_chat(conn, thread_id, body.content, body.request_id,
                           body.reply_to_event_id)
    ev = recv["event"]
    existing = conn.execute("SELECT * FROM turns WHERE request_id=?",
                            (body.request_id,)).fetchone()
    if recv["replayed"] and ev["status"] != "pending" and existing:
        am = ms.get_message(conn, existing["reply_message_id"]) \
            if existing["reply_message_id"] else None
        return {"replayed": True, "event": _event_public(ev),
                "result": {"status": existing["status"],
                           "reply_text": am["content"] if am else None},
                "assistant_message": am, "turn_id": existing["id"],
                "usage": app.state.metering.turn_usage(existing["id"])}
    if existing:
        turn_id = existing["id"]
        if existing["reply_message_id"] and not existing["stop_reason"]:
            am = ms.get_message(conn, existing["reply_message_id"])
            return {"replayed": True, "event": _event_public(ev),
                    "result": {"status": existing["status"],
                               "reply_text": am["content"]},
                    "assistant_message": am, "turn_id": turn_id,
                    "usage": app.state.metering.turn_usage(turn_id)}
        attempt_id = existing["attempt_id"] or str(uuid.uuid4())
        conn.execute(
            """UPDATE turns SET attempt_id=?, status='judging', stop_reason=NULL,
                   thinking_level=?, updated_at=? WHERE id=?""",
            (attempt_id, thinking_level, ms.now_ms(), turn_id))
    else:
        attempt_id = str(uuid.uuid4())
        cur = conn.execute(
            """INSERT INTO turns(thread_id, request_id, event_id, status, attempt_id,
                   thinking_level, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)""",
            (thread_id, body.request_id, ev["id"], "judging", attempt_id,
             thinking_level, ms.now_ms(), ms.now_ms()))
        turn_id = cur.lastrowid
    in_flight = app.state.turn_tasks.get(turn_id)
    if in_flight is not None and not in_flight.done():
        task = in_flight  # 同 request_id 并发提交：只允许一个执行者
    else:
        task = asyncio.create_task(_run_turn(app, thread_id, turn_id, attempt_id))
        app.state.turn_tasks[turn_id] = task
        task.add_done_callback(lambda _t: app.state.turn_tasks.pop(turn_id, None))
        app.state.active_replies.setdefault(turn_id, {"attempt_id": attempt_id,
                                                      "seq": 0, "partial": ""})
    if app.state.store.data.get("streaming", "on") != "on":
        await task
        am = ms.get_message(conn, conn.execute(
            "SELECT reply_message_id FROM turns WHERE id=?", (turn_id,)).fetchone()[
            "reply_message_id"]) if conn.execute(
            "SELECT reply_message_id FROM turns WHERE id=?", (turn_id,)).fetchone()[
            "reply_message_id"] else None
        turn_row = conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
        result = {"status": turn_row["status"],
                  "reply_text": am["content"] if am else None}
        if turn_row["status"] == "failed":
            ev_row = ms.get_event(conn, ev["id"])
            res = ms.jloads(ev_row["result_json"]) or {}
            if res.get("last_error"):
                result["last_error"] = res["last_error"]
        return {"replayed": recv["replayed"], "event": _event_public(ms.get_event(conn, ev["id"])),
                "result": result, "assistant_message": am, "turn_id": turn_id,
                "attempt_id": attempt_id,
                "usage": app.state.metering.turn_usage(turn_id)}
    return {"replayed": recv["replayed"], "streaming": True,
            "event": _event_public(ev), "turn_id": turn_id,
            "attempt_id": attempt_id,
            "assistant_message": None,
            "result": {"status": "judging"}}


@router.post("/api/threads/{thread_id}/turns/{turn_id}/stop")
async def stop_turn(request: Request, thread_id: int, turn_id: int,
                    body: dict | None = None):
    app = request.app
    conn = app.state.conn
    ms.get_thread(conn, thread_id)
    turn = conn.execute("SELECT * FROM turns WHERE id=? AND thread_id=?",
                        (turn_id, thread_id)).fetchone()
    if not turn:
        raise ServiceError("not_found", "轮次不存在", 404)
    attempt = (body or {}).get("attempt_id") or turn["attempt_id"]
    if turn["reply_message_id"]:
        raise ServiceError("invalid_state", "回复已完成，无法停止", 409)
    if turn["stop_reason"] == "stopped":
        return {"status": "stopped", "turn_id": turn_id}
    if attempt and turn["attempt_id"] and attempt != turn["attempt_id"]:
        raise ServiceError("attempt_mismatch", "执行尝试已变化，请刷新后重试", 409)
    with ms.transaction(conn):
        cur = conn.execute(
            """UPDATE turns SET stop_reason='stopped', status='failed', updated_at=?
               WHERE id=? AND reply_message_id IS NULL
               AND (stop_reason IS NULL OR stop_reason='')""",
            (ms.now_ms(), turn_id))
    if not cur.rowcount:
        raise ServiceError("invalid_state", "轮次状态已变化，无法停止", 409)
    task = app.state.turn_tasks.get(turn_id)
    if task and not task.done():
        task.cancel()
    # 任务可能尚未开始执行（取消即结束），此时由这里保存片段；重复调用幂等
    _persist_stopped(conn, turn_id, thread_id,
                     app.state.active_replies.get(turn_id, {}).get("partial", ""))
    return {"status": "stopped", "turn_id": turn_id}


@router.post("/api/events/{event_id}/retry-extraction")
async def retry_extraction(request: Request, event_id: int):
    app = request.app
    conn = app.state.conn
    row = conn.execute("SELECT * FROM turns WHERE event_id=?", (event_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "该事件没有轮次记录", 404)
    if row["status"] not in ("failed", "replied"):
        raise ServiceError("invalid_state", f"轮次状态 {row['status']} 不可重试提取", 409)
    conn.execute("UPDATE turns SET status='judging', stop_reason=NULL, updated_at=? "
                 "WHERE id=?", (ms.now_ms(), row["id"]))
    res = app.state.scheduler(row["id"])
    if hasattr(res, "__await__"):
        await res
    return {"ok": True, "turn_id": row["id"]}


@router.get("/api/threads/{thread_id}/events")
async def thread_events(request: Request, thread_id: int):
    app = request.app
    ms.get_thread(app.state.conn, thread_id)
    key = f"thread-{thread_id}"

    async def gen():
        q = app.state.bus.subscribe(key)
        try:
            conn = app.state.conn
            active = app.state.active_replies.get(
                _latest_active_turn(conn, thread_id))
            snap = {"type": "snapshot",
                    "review_pending": review.pending_count(conn),
                    "active": active,
                    "turns": [dict(r) for r in conn.execute(
                        "SELECT id, status, attempt_id, reply_message_id FROM turns "
                        "WHERE thread_id=? ORDER BY id DESC LIMIT 5", (thread_id,))]}
            yield {"event": "snapshot", "data": json.dumps(snap, ensure_ascii=False)}
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                yield {"event": ev.get("type", "message"),
                       "data": json.dumps(ev, ensure_ascii=False)}
        finally:
            app.state.bus.unsubscribe(key, q)

    return EventSourceResponse(gen())


def _latest_active_turn(conn, thread_id: int) -> int:
    row = conn.execute(
        "SELECT id FROM turns WHERE thread_id=? AND status='judging' "
        "ORDER BY id DESC LIMIT 1", (thread_id,)).fetchone()
    return row["id"] if row else -1


# ---------- 记忆（项目记忆） ----------

@router.get("/api/projects/{project_id}/memories")
def get_memories(request: Request, project_id: int, at: int | None = None,
                 include_archived: bool = False):
    return ms.list_memories(_conn(request), project_id, at=at,
                            include_archived=include_archived)


def _snippet(text: str, q: str, width: int = 60) -> str:
    text = (text or "").replace("\n", " ")
    pos = text.lower().find(q.lower())
    if pos < 0:
        return text[:width]
    start = max(0, pos - width // 2)
    end = min(len(text), pos + len(q) + width // 2)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


@router.get("/api/search")
def search(request: Request, q: str = "", limit: int = 20):
    q = (q or "").strip()
    if not q:
        return {"query": q, "projects": [], "threads": []}
    conn = _conn(request)
    like = f"%{q}%"
    limit = max(1, min(limit, 50))
    projects = [dict(r) for r in conn.execute(
        "SELECT id, name FROM projects WHERE deleted_at IS NULL AND name LIKE ? "
        "ORDER BY name LIMIT ?",
        (like, limit))]
    rows = conn.execute(
        """SELECT t.id, t.project_id, t.title, p.name AS project_name,
                  (SELECT content FROM messages m WHERE m.thread_id=t.id
                   ORDER BY m.id ASC LIMIT 1) AS preview
           FROM threads t JOIN projects p ON p.id=t.project_id
           WHERE p.deleted_at IS NULL AND t.deleted_at IS NULL AND (t.title LIKE ?
                 OR EXISTS (SELECT 1 FROM messages m WHERE m.thread_id=t.id
                            AND m.content LIKE ?))
           ORDER BY t.id DESC LIMIT ?""", (like, like, limit)).fetchall()
    threads = []
    for r in rows:
        d = dict(r)
        preview = d.get("preview") or ""
        if q.lower() not in (d.get("title") or "").lower() \
                and q.lower() not in preview.lower():
            hit = conn.execute(
                "SELECT content FROM messages WHERE thread_id=? AND content LIKE ? "
                "ORDER BY id LIMIT 1", (d["id"], like)).fetchone()
            preview = hit["content"] if hit else preview
        d["snippet"] = _snippet(preview, q)
        threads.append(d)
    return {"query": q, "projects": projects, "threads": threads}


@router.post("/api/projects/{project_id}/memories", status_code=201)
def post_memory(request: Request, project_id: int, body: dict | None = None):
    body = body or {}
    kind = body.get("kind")
    scope = body.get("scope", "project")
    value = body.get("value")
    if kind not in ("task", "focus", "decision", "report_preference"):
        raise ServiceError("validation_error", "记忆类型不合法")
    if scope not in ("project", "personal"):
        raise ServiceError("validation_error", "作用范围不合法")
    if scope == "personal" and kind != "report_preference":
        raise ServiceError("scope_error", "只有周报偏好支持个人作用范围")
    if not isinstance(value, dict) or not value:
        raise ServiceError("validation_error", "缺少记忆字段")
    conn = _conn(request)
    ms.get_project(conn, project_id)
    with ms.transaction(conn):
        cur = conn.execute(
            """INSERT INTO memory_events(request_id, project_id, source, status,
                   request_json, created_at) VALUES(?,?,?,?,?,?)""",
            (f"panel-{uuid.uuid4()}", project_id, "panel", "pending",
             ms.jdumps({"kind": kind, "value": value, "scope": scope}), ms.now_ms()))
        event_id = cur.lastrowid
    res = ms.commit_changes(conn, event_id, project_id,
                            [{"kind": kind, "value": value, "scope": scope}])
    if not res["applied"]:
        raise ServiceError("invalid_state", "没有产生新的记忆版本", 409)
    return {"item": res["applied"][0], "commit_status": res["status"]}


@router.post("/api/profile", status_code=201)
def post_profile(request: Request, body: dict | None = None):
    body = body or {}
    text = (body.get("text") or "").strip()
    if not text:
        raise ServiceError("validation_error", "画像内容不能为空")
    if body.get("dimension") not in ("preference", "habit", "goal", "fact", "experience"):
        raise ServiceError("validation_error", "画像维度不合法")
    if body.get("scope", "personal") not in ("project", "personal"):
        raise ServiceError("validation_error", "作用范围不合法")
    payload = {"type": "profile", "dimension": body["dimension"],
               "claim_key": body.get("claim_key") or ms.make_key(text),
               "text": text, "value": body.get("value"),
               "aliases": body.get("aliases") or [],
               "scope": body.get("scope", "personal")}
    res = profile.apply_claim(_conn(request), payload, source_kind="panel",
                              source_ref=0, thread_id=None, message_id=None,
                              project_id=body.get("project_id"))
    return res


@router.get("/api/memories/{item_id}/versions")
def get_versions(request: Request, item_id: int):
    return ms.list_versions(_conn(request), item_id)


@router.get("/api/messages/{message_id}")
def get_message_source(request: Request, message_id: int):
    return ms.get_message_source(_conn(request), message_id)


@router.patch("/api/memories/{item_id}")
def patch_memory(request: Request, item_id: int, body: MemoryPatch):
    return ms.manual_edit(_conn(request), item_id, body.request_id,
                          body.expected_version, value=body.value,
                          archive=body.archive)


# ---------- 审核 / 画像 ----------

@router.get("/api/review")
def get_review(request: Request, status: str = "pending"):
    conn = _conn(request)
    return {"items": review.list_review(conn, status),
            "pending": review.pending_count(conn)}


@router.post("/api/review/{review_id}/decide")
def decide_review(request: Request, review_id: int, body: dict):
    res = review.decide(_conn(request), review_id, body.get("action", "approve"),
                        body.get("edits"))
    request.app.state.bus.publish("global",
                                  {"type": "review",
                                   "pending": review.pending_count(_conn(request))})
    request.app.state.bus.publish(f"thread-{res.get('thread_id', 0)}",
                                  {"type": "review", "review_id": review_id})
    return res


@router.get("/api/profile")
def get_profile(request: Request, project_id: int | None = None,
                include_archived: bool = False):
    return {"claims": profile.list_claims(_conn(request), project_id, include_archived)}


@router.get("/api/profile/context")
def profile_context(request: Request, thread_id: int, query: str = ""):
    conn = _conn(request)
    thread = ms.get_thread(conn, thread_id)
    return profile.context(conn, thread_id, thread["project_id"], query)


@router.get("/api/profile/{claim_id}/versions")
def profile_versions(request: Request, claim_id: int):
    return {"versions": profile.versions(_conn(request), claim_id)}


@router.patch("/api/profile/{claim_id}")
def patch_profile(request: Request, claim_id: int, body: dict):
    return profile.patch(_conn(request), claim_id, body.get("expected_version", 0),
                         text=body.get("text"), value=body.get("value"),
                         aliases=body.get("aliases"), archive=bool(body.get("archive")))


# ---------- 记忆学习 / 重新分析 ----------

@router.get("/api/memory/graph")
def memory_graph(request: Request, scope: str = "project", project_id: int | None = None,
                 q: str = "", kind: str | None = None, status: str = "active",
                 focus: str | None = None, expand: bool = False, limit: int = 120):
    return graph.build_graph(_conn(request), scope=scope, project_id=project_id,
                             q=q, kind=kind, status=status, focus=focus,
                             expand=expand, limit=limit)


@router.post("/api/memory/relations", status_code=201)
def add_memory_relation(request: Request, body: dict | None = None):
    body = body or {}
    return graph.create_relation(
        _conn(request), scope=body.get("scope", "project"),
        project_id=body.get("project_id"),
        left=body.get("left") or {}, right=body.get("right") or {},
        note=body.get("note", ""), request_id=body.get("request_id"))


@router.delete("/api/memory/relations/{relation_id}", status_code=204)
def delete_memory_relation(request: Request, relation_id: int):
    graph.remove_relation(_conn(request), relation_id)
    return JSONResponse(status_code=204, content=None)


@router.get("/api/memory/analysis")
def get_analysis(request: Request, project_id: int | None = None, scope: str = "project"):
    return analysis.latest_job(_conn(request), project_id, scope)


@router.post("/api/memory/analysis", status_code=202)
async def start_analysis(request: Request, body: dict | None = None):
    body = body or {}
    scope = body.get("scope", "project")
    project_id = body.get("project_id")
    if scope not in ("project", "all"):
        raise ServiceError("validation_error", "scope 需为 project 或 all")
    if scope == "project" and not project_id:
        raise ServiceError("validation_error", "项目范围分析需要 project_id")
    job = analysis.create_job(_conn(request), scope, project_id)
    task = asyncio.create_task(analysis.run_job(request.app, job["id"]))
    request.app.state.analysis_tasks[job["id"]] = task
    task.add_done_callback(lambda _t: request.app.state.analysis_tasks.pop(job["id"], None))
    return job


@router.post("/api/memory/analysis/{job_id}/retry", status_code=202)
async def retry_analysis(request: Request, job_id: int):
    job = analysis.get_job(_conn(request), job_id)
    if job["status"] == "running":
        raise ServiceError("invalid_state", "分析任务正在运行", 409)
    task = asyncio.create_task(analysis.run_job(request.app, job_id))
    request.app.state.analysis_tasks[job_id] = task
    task.add_done_callback(lambda _t: request.app.state.analysis_tasks.pop(job_id, None))
    return analysis.get_job(_conn(request), job_id)


# ---------- Providers / 模型 ----------

@router.get("/api/providers")
def get_providers(request: Request):
    store = request.app.state.store
    from .providers import TEMPLATES
    return {"providers": store.list_public(), "active": store.data.get("active"),
            "roles": store.data.get("roles", {}), "templates": TEMPLATES}


@router.post("/api/providers", status_code=201)
def post_provider(request: Request, body: dict):
    return request.app.state.store.upsert(body)


@router.put("/api/providers/{provider_id}")
def put_provider(request: Request, provider_id: str, body: dict):
    body = {**body, "id": provider_id}
    return request.app.state.store.upsert(body)


@router.delete("/api/providers/{provider_id}")
def delete_provider(request: Request, provider_id: str):
    request.app.state.store.delete(provider_id)
    return {"ok": True}


@router.post("/api/providers/{provider_id}/test")
async def test_provider(request: Request, provider_id: str, body: dict | None = None):
    model = (body or {}).get("model_id")
    store = request.app.state.store
    p = store.get(provider_id)
    model = model or p["models"][0]["id"]
    client = request.app.state.registry.client_for_provider(provider_id, model)
    return await client.check()


@router.post("/api/providers/import-env")
def import_env(request: Request):
    import os
    rec = request.app.state.store.import_env(os.environ)
    return {"imported": bool(rec), "provider": rec}


@router.get("/api/models/catalog")
def models_catalog(request: Request):
    return {"models": request.app.state.store.catalog()}


@router.put("/api/models/active")
def set_active(request: Request, body: dict):
    request.app.state.store.set_active(body["provider_id"], body["model_id"])
    return {"active": request.app.state.store.data["active"]}


@router.put("/api/models/roles")
def set_roles(request: Request, body: dict):
    store = request.app.state.store
    role = body.get("role")
    if body.get("provider_id"):
        store.set_role(role, {"provider_id": body["provider_id"],
                              "model_id": body["model_id"]})
    else:
        store.set_role(role, None)
    return {"roles": store.data.get("roles", {})}


# ---------- 计量 ----------

@router.get("/api/usage/summary")
def usage_summary(request: Request, group: str = "day",
                  frm: str | None = Query(None, alias="from"),
                  to: str | None = None):
    return {"buckets": request.app.state.metering.summary(group, frm, to)}


@router.get("/api/usage/calls")
def usage_calls(request: Request, thread_id: int | None = None,
                run_id: int | None = None, limit: int = 200):
    return {"calls": request.app.state.metering.calls(thread_id, run_id, limit)}


@router.get("/api/threads/{thread_id}/stats")
def thread_stats(request: Request, thread_id: int):
    ms.get_thread(_conn(request), thread_id)
    return request.app.state.metering.stats(thread_id)


@router.put("/api/usage/prices")
def set_prices(request: Request, body: dict):
    request.app.state.store.set_prices(body)
    return {"prices": request.app.state.store.prices()}


# ---------- 设置 / 模型状态 ----------

@router.get("/api/settings")
def get_settings(request: Request):
    d = request.app.state.store.data
    out = {k: d.get(k, v) for k, v in SETTINGS_DEFAULTS.items()}
    out["data_dir"] = str(request.app.state.data_dir)
    out["exports_dir"] = str(request.app.state.exports_dir)
    out["version"] = "0.2.0"
    return out


@router.put("/api/settings")
def put_settings(request: Request, body: dict):
    d = request.app.state.store.data
    for key, allowed in ENUMS.items():
        if key in body:
            if body[key] not in allowed:
                raise ServiceError("validation_error", f"{key} 取值不合法")
            d[key] = body[key]
    for key in BOOL_FIELDS:
        if key in body:
            d[key] = bool(body[key])
    if "nickname" in body:
        d["nickname"] = str(body["nickname"] or "").strip()[:40]
    request.app.state.store._save()
    out = {k: d.get(k, v) for k, v in SETTINGS_DEFAULTS.items()}
    out["data_dir"] = str(request.app.state.data_dir)
    out["exports_dir"] = str(request.app.state.exports_dir)
    out["version"] = "0.2.0"
    return out


@router.get("/api/model/status")
def model_status(request: Request):
    return request.app.state.registry.status()


@router.post("/api/model/check")
async def model_check(request: Request, body: dict | None = None):
    body = body or {}
    role = body.get("role") or "reply"
    if body.get("provider_id"):
        client = request.app.state.registry.client_for_provider(
            body["provider_id"], body.get("model_id") or
            request.app.state.store.get(body["provider_id"])["models"][0]["id"])
    else:
        client = request.app.state.registry.client_for(role)
    if role in ("extract", "judge"):
        from .judge import JUDGE_SYSTEM
        from .schemas import JudgeOutput
        sample = json.dumps({"user_message": "自检样本：我习惯用表格看对比",
                             "current_memories": [], "profile_injected": []},
                            ensure_ascii=False)
        try:
            raw = await client.complete_json(JUDGE_SYSTEM, sample,
                                             task_id="selfcheck:extract")
            JudgeOutput.model_validate(raw)
            return {"ok": True, "role": "extract", "model": client.config.model,
                    "structure_ok": True}
        except ServiceError as e:
            return {"ok": False, "role": "extract", "model": client.config.model,
                    "structure_ok": False, "error": {"code": e.code, "message": e.message}}
        except Exception as e:
            return {"ok": False, "role": "extract", "model": client.config.model,
                    "structure_ok": False,
                    "error": {"code": "invalid_output", "message": str(e)}}
    result = await client.check()
    result["role"] = "reply"
    return result
