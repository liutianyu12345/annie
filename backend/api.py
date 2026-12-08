"""本地 HTTP 接口。FastAPI 绑定回环地址，桌面端通过本地 HTTP 读写。"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import memory_service as ms
from .agents import run_chat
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
    return {"ok": True, "app": "Continuum"}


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


# ---------- 聊天与补答 ----------

@router.get("/api/threads/{thread_id}/messages")
def get_messages(request: Request, thread_id: int):
    conn = _conn(request)
    messages = ms.list_messages(conn, thread_id)
    events = []
    for ev in ms.list_thread_events(conn, thread_id):
        pub = _event_public(ev)
        pub["result"] = ms.jloads(ev["result_json"])
        events.append(pub)
    return {"thread": ms.get_thread(conn, thread_id),
            "messages": messages, "events": events}


@router.post("/api/threads/{thread_id}/messages")
async def post_message(request: Request, thread_id: int, body: ChatRequest):
    conn = _conn(request)
    thread = ms.get_thread(conn, thread_id)
    recv = ms.receive_chat(conn, thread_id, body.content, body.request_id,
                           body.reply_to_event_id)
    ev = recv["event"]
    if recv["replayed"] and ev["status"] != "pending":
        res = ms.jloads(ev["result_json"]) or {}
        am = None
        if res.get("assistant_message_id"):
            am = ms.get_message(conn, res["assistant_message_id"])
        return {"replayed": True, "event": _event_public(ev),
                "result": res, "assistant_message": am}
    out = await run_chat(conn, request.app.state.chat_graph, thread, recv)
    return {"replayed": recv["replayed"], "event": _event_public(out["event"]),
            "result": out["result"], "assistant_message": out["assistant_message"]}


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


# ---------- 模型状态 ----------

@router.get("/api/model/status")
def model_status(request: Request):
    return request.app.state.client.config.public_status()


@router.post("/api/model/check")
async def model_check(request: Request):
    return await request.app.state.client.check()
