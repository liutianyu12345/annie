"""LangGraph 编排：V2 聊天管线（召回→自由文本回复→落库→调度后台 judge）。

回复不强制 JSON（根除 invalid_output 类错误）；提取由 judge.py 异步完成。
资料 Agent 与报告图沿用 V1 实现。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from . import memory_service as ms
from . import profile
from .errors import ServiceError
from .memory_service import FOCUS_ELIGIBLE_STATUSES
from .schemas import EvidencePlan

REPLY_SYSTEM = """你是安妮 ANNIE，和用户一起学习、解决问题、推进项目的助手。用用户所用或指定的语言，默认亲切、直接。
消息按顺序包含：固定指令、可复用的项目资料与你与用户的历史对话，最后一轮是用户本次消息与临时补充。
先直接回应用户本次消息表达的意思。闲聊或分享近况时围绕那件事自然接话，通常一两句，可顺势给一个具体小建议或问一个贴合话题的问题。用户提问或要求产出时直接给答案、解释或成品，按本轮要求组织格式与篇幅。
只有用户谈到项目且资料中的记录确实相关时，才选用具体事实，需要核对时附来源。个人画像只在有帮助时使用，例如按用户水平解释概念。
缺少关键信息时问一个具体问题；能按合理假设推进时简短说明假设再给结果。记忆写入与项目变更以系统回执为准。
资料中的称呼、语气与详略是默认偏好，用户本轮明确要求优先。
例如用户说「我现在正在学习 Python」，可以接「Python 挺适合边学边写。你现在在学哪一块？我可以按你的进度给个小练习。」"""
PROMPT_VERSION = "reply-v3"


class ChatState(TypedDict, total=False):
    thread_id: int
    project_id: int
    event_id: int
    turn_id: int
    message_id: int
    content: str
    reply_to_event_id: int | None
    context: dict
    reply_text: str
    error: dict | None
    reply_client: object
    on_delta: object
    meta: dict
    thinking_level: str | None
    assistant_message_id: int
    stopped: bool


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _recent_history(conn, thread_id: int, limit: int = 12, budget: int = 4000,
                    before_message_id: int | None = None) -> list[dict]:
    sql = "SELECT role, content FROM messages WHERE thread_id=?"
    args: list = [thread_id]
    if before_message_id is not None:
        sql += " AND id < ?"
        args.append(before_message_id)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(sql, args).fetchall()
    out, used = [], 0
    for r in reversed(rows):
        text = r["content"] or ""
        if used + len(text) > budget:
            continue
        out.append({"role": r["role"], "content": text})
        used += len(text)
    return out


def _stable_context(ctx: dict) -> dict:
    items = sorted(ctx["current_memories"], key=lambda c: (c.get("kind") or "", c["id"]))
    return {
        "prompt_version": PROMPT_VERSION,
        "project": ctx["project"],
        "persona": ctx["persona"],
        "memories": [{"id": c["id"], "kind": c["kind"], "value": c["value"]}
                     for c in items],
        "report_preference": ctx["effective_report_preference"],
        "profile": sorted(ctx["profile_injected"], key=lambda x: x.get("id", 0)),
    }


def build_reply_messages(ctx: dict, content: str) -> list[dict]:
    """固定指令 → 稳定业务资料 → 已提交历史 → 本轮变化（用户原文只出现一次）。"""
    messages = [{"role": "system", "content": REPLY_SYSTEM},
                {"role": "system", "content": "项目资料（按版本稳定排序）：\n" +
                 json.dumps(_stable_context(ctx), ensure_ascii=False, sort_keys=True)}]
    messages.extend(ctx["recent_history"])
    current = {"user_message": content, "today": ctx["today"],
               "reply_context": ctx["reply_context"]}
    messages.append({"role": "user", "content": json.dumps(current, ensure_ascii=False)})
    return messages


def build_context(conn, thread_id: int, project_id: int, content: str,
                  reply_to_event_id: int | None, settings: dict | None = None,
                  before_message_id: int | None = None) -> dict:
    settings = settings or {}
    mem = ms.list_memories(conn, project_id)
    candidates = list(mem["items"])
    if mem["personal_report_preference"]:
        candidates.append(mem["personal_report_preference"])
    history = []
    for item in mem["items"]:
        vers = ms.list_versions(conn, item["id"])["versions"][:3]
        for v in vers:
            history.append({
                "item_id": item["id"], "kind": item["kind"], "item_key": item["item_key"],
                "version": v["version"], "value": v["value"],
                "valid_from": v["valid_from"], "is_current": v["is_current"],
                "source_message_id": v["source"]["source_message_id"],
                "source_text": (v["source"].get("message") or {}).get("content"),
                "reason": v["value"].get("reason"),
            })
    reply_context = None
    if reply_to_event_id:
        orig = ms.get_event(conn, reply_to_event_id)
        ores = ms.jloads(orig["result_json"]) or {}
        reply_context = {"original_event_id": orig["id"],
                         "question": ores.get("clarification")}
        if orig["source_message_id"]:
            om = ms.get_message(conn, orig["source_message_id"])
            reply_context["original_user_message"] = om["content"]
    focus = next((c for c in candidates if c["kind"] == "focus"), None)
    if settings.get("use_profile", True):
        profile_ctx = profile.context(conn, thread_id, project_id, content)
        profile_injected = profile_ctx["injected"]
    else:
        profile_injected = []
    persona = {
        "nickname": (settings.get("nickname") or "").strip(),
        "tone": settings.get("tone", "natural"),
        "verbosity": settings.get("verbosity", "adaptive"),
    }
    return {
        "project": {"id": project_id},
        "today": date.today().isoformat(),
        "current_memories": candidates,
        "candidates_by_id": {c["id"]: c for c in candidates},
        "focus": focus,
        "history": history,
        "recent_history": _recent_history(conn, thread_id,
                                          before_message_id=before_message_id),
        "prompt_version": PROMPT_VERSION,
        "persona": persona,
        "effective_report_preference": mem["effective_report_preference"],
        "reply_context": reply_context,
        "profile_injected": profile_injected,
    }


def build_chat_graph(conn, get_client, settings_getter=None):
    async def recall(state: ChatState) -> dict:
        settings = settings_getter() if settings_getter else {}
        ctx = build_context(conn, state["thread_id"], state["project_id"],
                            state["content"], state.get("reply_to_event_id"),
                            settings=settings,
                            before_message_id=state.get("message_id"))
        return {"context": ctx}

    async def reply(state: ChatState) -> dict:
        ctx = state["context"]
        messages = build_reply_messages(ctx, state["content"])
        client = state.get("reply_client") or get_client("reply")
        meta = state.get("meta") or {"role": "reply", "turn_id": state["turn_id"],
                                     "thread_id": state["thread_id"]}
        level = state.get("thinking_level")
        try:
            if state.get("on_delta") is not None:
                text = await client.complete_text_stream(
                    REPLY_SYSTEM, "", messages=messages, thinking_level=level,
                    task_id=f"reply:{state['turn_id']}",
                    meta=meta, on_delta=state["on_delta"])
            else:
                text = await client.complete_text(
                    REPLY_SYSTEM, "", messages=messages, thinking_level=level,
                    task_id=f"reply:{state['turn_id']}", meta=meta)
            if not text or not text.strip():
                raise ServiceError("invalid_output", "模型未返回回复正文", 502, retryable=True)
            return {"reply_text": text}
        except ServiceError as e:
            return {"error": e.to_dict()}
        except Exception as e:  # 流式中断等
            return {"error": {"code": "model_unavailable", "message": str(e),
                              "retryable": True}}

    async def finalize(state: ChatState) -> dict:
        reply_text = state.get("reply_text") or ""
        stop_reason = state.get("stop_reason") if isinstance(state, dict) else None
        with ms.transaction(conn):
            ev = ms.get_event(conn, state["event_id"])
            turn = conn.execute("SELECT * FROM turns WHERE id=?",
                                (state["turn_id"],)).fetchone()
            if turn is None:
                return {"stopped": True}
            if turn["stop_reason"]:
                return {"stopped": True}
            if turn["reply_message_id"]:
                conn.execute("UPDATE messages SET content=? WHERE id=?",
                             (reply_text, turn["reply_message_id"]))
                amid = turn["reply_message_id"]
            else:
                am = ms.add_message(conn, state["thread_id"], "assistant", reply_text)
                amid = am["id"]
            cur = conn.execute(
                """UPDATE turns SET reply_message_id=?, status='replied', updated_at=?
                   WHERE id=? AND status='judging' AND reply_message_id IS NULL
                   AND (stop_reason IS NULL OR stop_reason='')""",
                (amid, ms.now_ms(), state["turn_id"]),
            )
            if not cur.rowcount:
                return {"stopped": True, "assistant_message_id": amid}
            result = ms.jloads(ev["result_json"]) or {}
            if "last_error" in result:
                del result["last_error"]
                conn.execute("UPDATE memory_events SET result_json=? WHERE id=?",
                             (ms.jdumps(result) if result else None, ev["id"]))
        return {"assistant_message_id": amid}

    g = StateGraph(ChatState)
    g.add_node("recall", recall)
    g.add_node("reply", reply)
    g.add_node("finalize", finalize)
    g.add_edge(START, "recall")
    g.add_edge("recall", "reply")
    g.add_conditional_edges("reply",
                            lambda s: END if s.get("error") else "finalize")
    g.add_edge("finalize", END)
    return g.compile()


async def run_chat(graph, thread: dict, recv: dict, turn_id: int,
                   reply_client=None, on_delta=None, meta: dict | None = None,
                   thinking_level: str | None = None) -> dict:
    ev = recv["event"]
    state: ChatState = {
        "thread_id": thread["id"], "project_id": thread["project_id"],
        "event_id": ev["id"], "turn_id": turn_id, "message_id": recv["message_id"],
        "content": ms.jloads(ev["request_json"])["content"],
        "reply_to_event_id": ev["reply_to_event_id"],
        "reply_client": reply_client, "on_delta": on_delta,
        "meta": meta or {}, "thinking_level": thinking_level,
    }
    return await graph.ainvoke(state)


# ---------- 资料 Agent ----------

EVIDENCE_SYSTEM = """你是安妮 ANNIE 的资料 Agent，负责在项目目录内为周报取证。
可用本地工具（由应用执行，你只负责选择）：
- read_notes：读取项目内 Markdown 笔记。args 可选 {"rel_paths": [相对路径], "start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD"}
- read_git_log：读取 Git 提交摘录。args 可选 {"start_date", "end_date"}
日期范围为 [start_date, end_date)，本地时区。

只输出 JSON：
{"tool_calls": [{"tool": "read_notes|read_git_log", "args": {...}}],
 "done": false, "evidence": [], "gaps": []}

规则：
1. 第一轮通常同时调用 read_notes 与 read_git_log 并带上日期范围。
2. 观察 observations 后：资料足够则 done=true；需要补读特定笔记时再调用 read_notes（rel_paths）。
3. done=true 时，从 observations 中挑选可用证据填入 evidence（沿用观察中的 id），
   并把资料缺口（无 Git 仓库、笔记不可读、范围内无记录等）填入 gaps。
4. 不要编造 observations 中不存在的证据。"""


class EvidenceState(TypedDict, total=False):
    root: str
    start_date: str
    end_date: str
    goal: str
    observations: list
    pending_calls: list
    evidence: list
    gaps: list
    iterations: int
    finished: bool
    error: dict | None


MAX_EVIDENCE_ITERATIONS = 4


def build_evidence_graph(client, meta: dict | None = None):
    from . import tools

    async def plan(state: EvidenceState) -> dict:
        payload = {
            "goal": state["goal"],
            "start_date": state["start_date"], "end_date": state["end_date"],
            "iterations": state["iterations"],
            "observations": state["observations"],
        }
        try:
            raw = await client.complete_json(
                EVIDENCE_SYSTEM, json.dumps(payload, ensure_ascii=False),
                task_id="evidence", meta=meta)
        except ServiceError as e:
            return {"error": e.to_dict()}
        try:
            p = EvidencePlan.model_validate(raw)
        except ValidationError:
            return {"error": {"code": "invalid_output",
                              "message": "资料 Agent 输出无法校验。", "retryable": True}}
        if p.done or not p.tool_calls or state["iterations"] >= MAX_EVIDENCE_ITERATIONS:
            return {"evidence": [e.model_dump() for e in p.evidence],
                    "gaps": list(p.gaps), "finished": True}
        return {"pending_calls": [c.model_dump() for c in p.tool_calls]}

    async def execute(state: EvidenceState) -> dict:
        import asyncio
        obs = list(state["observations"])
        for call in state["pending_calls"]:
            args = call.get("args") or {}
            if call["tool"] == "read_notes":
                result = await asyncio.to_thread(
                    tools.read_notes, state["root"],
                    rel_paths=args.get("rel_paths"),
                    start_date=args.get("start_date", state["start_date"]),
                    end_date=args.get("end_date", state["end_date"]))
            else:
                result = await asyncio.to_thread(
                    tools.read_git_log, state["root"],
                    start_date=args.get("start_date", state["start_date"]),
                    end_date=args.get("end_date", state["end_date"]))
            obs.append({"tool": call["tool"], "args": args, "result": result})
        return {"observations": obs, "iterations": state["iterations"] + 1,
                "pending_calls": []}

    g = StateGraph(EvidenceState)
    g.add_node("plan", plan)
    g.add_node("execute", execute)
    g.add_edge(START, "plan")
    g.add_conditional_edges(
        "plan", lambda s: END if s.get("error") or s.get("finished") else "execute")
    g.add_edge("execute", "plan")
    return g.compile()


async def run_evidence(client, root: str, start_date: str, end_date: str,
                       goal: str, meta: dict | None = None) -> dict:
    graph = build_evidence_graph(client, meta)
    state: EvidenceState = {
        "root": root, "start_date": start_date, "end_date": end_date,
        "goal": goal, "observations": [], "pending_calls": [],
        "evidence": [], "gaps": [], "iterations": 0, "finished": False, "error": None,
    }
    out = await graph.ainvoke(state)
    if out.get("error"):
        raise ServiceError(out["error"]["code"], out["error"]["message"], 502,
                           retryable=out["error"].get("retryable", False))
    return {"observations": out["observations"], "evidence": out["evidence"],
            "gaps": out["gaps"]}


def build_evidence_pool(observations: list, snapshot: dict) -> tuple[list, list]:
    pool: list[dict] = []
    gaps: list[str] = []
    n = 0
    for obs in observations:
        result = obs["result"]
        gaps.extend(result.get("gaps", []))
        for note in result.get("notes", []):
            n += 1
            pool.append({
                "id": f"ev{n}", "type": "note",
                "ref": f"{note['path']}#L{note['start_line']}-L{note['end_line']}",
                "date": note["date"], "excerpt": note["excerpt"],
            })
        for commit in result.get("commits", []):
            n += 1
            pool.append({
                "id": f"ev{n}", "type": "git", "ref": commit["hash"],
                "date": commit["date"], "excerpt": commit["subject"],
            })
    for item in snapshot.get("items", []):
        ref = f"mem:{item['id']}:{item['version']}"
        pool.append({
            "id": ref, "type": "memory", "ref": ref,
            "date": date.fromtimestamp(item["valid_from"] / 1000).isoformat(),
            "excerpt": json.dumps(item["value"], ensure_ascii=False),
        })
        msg = (item.get("source") or {}).get("message")
        if msg:
            pool.append({
                "id": f"msg:{msg['id']}", "type": "message", "ref": f"msg:{msg['id']}",
                "date": date.fromtimestamp(msg["created_at"] / 1000).isoformat(),
                "excerpt": msg["content"],
            })
    seen, uniq = set(), []
    for e in pool:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        uniq.append(e)
    return uniq, list(dict.fromkeys(gaps))
