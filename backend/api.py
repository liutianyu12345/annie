"""本地 HTTP 接口：V1 保留＋V2（turns/judge/审核/画像/providers/计量/设置）。"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from . import memory_service as ms
from . import profile, review
from .agents import run_chat
from .errors import ServiceError
from .schemas import ChatRequest, MemoryPatch, ProjectCreate

router = APIRouter()


def _conn(request: Request):
    return request.app.state.conn


def _event_public(ev: dict) -> dict:
    return {k: ev[k] for k in ("id", "request_id", "project_id", "source",
                               "source_message_id", "reply_to_event_id",
                               "status", "created_at", "handled_at")}


@router.get("/api/health")
def health():
    return {"ok": True, "app": "ANNIE"}


# ---------- 项目与会话 ----------

@router.get("/api/projects")
def get_projects(request: Request):
    return {"projects": ms.list_projects(_conn(request))}


@router.post("/api/projects", status_code=201)
def post_project(request: Request, body: ProjectCreate):
    return ms.create_project(_conn(request), body.name, body.root_path)


@router.get("/api/projects/{project_id}/threads")
def get_threads(request: Request, project_id: int):
    return {"threads": ms.list_threads(_conn(request), project_id)}


@router.post("/api/projects/{project_id}/threads", status_code=201)
def post_thread(request: Request, project_id: int):
    return ms.create_thread(_conn(request), project_id)


# ---------- 聊天（V2 管线） ----------

@router.get("/api/threads/{thread_id}/messages")
def get_messages(request: Request, thread_id: int):
    conn = _conn(request)
    messages = ms.list_messages(conn, thread_id)
    events = []
    for ev in ms.list_thread_events(conn, thread_id):
        pub = _event_public(ev)
        pub["result"] = ms.jloads(ev["result_json"])
        events.append(pub)
    turns = [dict(r) for r in conn.execute(
        "SELECT * FROM turns WHERE thread_id=? ORDER BY id", (thread_id,))]
    for t in turns:
        t["usage"] = request.app.state.metering.turn_usage(t["id"])
    return {"thread": ms.get_thread(conn, thread_id),
            "messages": messages, "events": events, "turns": turns}


@router.post("/api/threads/{thread_id}/messages")
async def post_message(request: Request, thread_id: int, body: ChatRequest):
    app = request.app
    conn = app.state.conn
    thread = ms.get_thread(conn, thread_id)
    recv = ms.receive_chat(conn, thread_id, body.content, body.request_id,
                           body.reply_to_event_id)
    ev = recv["event"]
    turn_row = conn.execute("SELECT * FROM turns WHERE request_id=?",
                            (body.request_id,)).fetchone()
    if recv["replayed"] and ev["status"] != "pending" and turn_row:
        am = ms.get_message(conn, turn_row["reply_message_id"]) \
            if turn_row["reply_message_id"] else None
        return {"replayed": True, "event": _event_public(ev),
                "result": {"status": turn_row["status"],
                           "reply_text": am["content"] if am else None},
                "assistant_message": am, "turn_id": turn_row["id"],
                "usage": app.state.metering.turn_usage(turn_row["id"])}
    if turn_row:
        turn_id = turn_row["id"]
    else:
        cur = conn.execute(
            """INSERT INTO turns(thread_id, request_id, event_id, status, created_at, updated_at)
               VALUES(?,?,?,?,?,?)""",
            (thread_id, body.request_id, ev["id"], "judging", ms.now_ms(), ms.now_ms()))
        turn_id = cur.lastrowid
    out = await run_chat(conn, app.state.chat_graph, thread, recv, turn_id, app.state.scheduler)
    app.state.bus.publish(f"thread-{thread_id}",
                          {"type": "replied", "turn_id": turn_id,
                           "message_id": out["assistant_message"]["id"]
                           if out["assistant_message"] else None})
    return {"replayed": recv["replayed"], "event": _event_public(out["event"]),
            "result": out["result"], "assistant_message": out["assistant_message"],
            "turn_id": turn_id, "usage": app.state.metering.turn_usage(turn_id)}


@router.post("/api/events/{event_id}/retry-extraction")
async def retry_extraction(request: Request, event_id: int):
    app = request.app
    conn = app.state.conn
    row = conn.execute("SELECT * FROM turns WHERE event_id=?", (event_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "该事件没有轮次记录", 404)
    if row["status"] not in ("failed", "replied"):
        raise ServiceError("invalid_state", f"轮次状态 {row['status']} 不可重试提取", 409)
    conn.execute("UPDATE turns SET status='judging', updated_at=? WHERE id=?",
                 (ms.now_ms(), row["id"]))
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
            snap = {"type": "snapshot",
                    "review_pending": review.pending_count(app.state.conn),
                    "turns": [dict(r) for r in app.state.conn.execute(
                        "SELECT id, status FROM turns WHERE thread_id=? ORDER BY id DESC LIMIT 5",
                        (thread_id,))]}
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


# ---------- 记忆查询与来源 ----------

@router.get("/api/projects/{project_id}/memories")
def get_memories(request: Request, project_id: int, at: int | None = None,
                 include_archived: bool = False):
    return ms.list_memories(_conn(request), project_id, at=at,
                            include_archived=include_archived)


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


# ---------- 审核 ----------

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
    return res


# ---------- 画像 ----------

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
def put_provider(request: Request, provider_id: int | str, body: dict):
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
    return request.app.state.metering.stats(thread_id)


@router.put("/api/usage/prices")
def set_prices(request: Request, body: dict):
    request.app.state.store.set_prices(body)
    return {"prices": request.app.state.store.prices()}


# ---------- 设置 / 模型状态 ----------

@router.get("/api/settings")
def get_settings(request: Request):
    d = request.app.state.store.data
    return {"review_mode": d.get("review_mode", "auto"),
            "extraction_mode": d.get("extraction_mode", "async")}


@router.put("/api/settings")
def put_settings(request: Request, body: dict):
    d = request.app.state.store.data
    if body.get("review_mode") in ("auto", "manual"):
        d["review_mode"] = body["review_mode"]
    if body.get("extraction_mode") in ("async", "sync_fallback"):
        d["extraction_mode"] = body["extraction_mode"]
    request.app.state.store._save()
    return {"review_mode": d.get("review_mode", "auto"),
            "extraction_mode": d.get("extraction_mode", "async")}


@router.get("/api/model/status")
def model_status(request: Request):
    return request.app.state.registry.status()


@router.post("/api/model/check")
async def model_check(request: Request, body: dict | None = None):
    body = body or {}
    if body.get("provider_id"):
        client = request.app.state.registry.client_for_provider(
            body["provider_id"], body.get("model_id") or
            request.app.state.store.get(body["provider_id"])["models"][0]["id"])
    else:
        client = request.app.state.registry.client_for("reply")
    return await client.check()
