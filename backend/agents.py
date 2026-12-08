"""LangGraph 编排：V2 聊天管线（召回→自由文本回复→落库→调度后台 judge）。

回复不强制 JSON（根除 invalid_output 类错误）；提取由 judge.py 异步完成。
资料 Agent 与报告图沿用 V1 实现。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from . import memory_service as ms
from . import profile
from .errors import ServiceError
from .memory_service import FOCUS_ELIGIBLE_STATUSES
from .schemas import EvidencePlan

REPLY_SYSTEM = """你是安妮 ANNIE，本地个人项目 Agent。用中文自然语言回复用户（自由文本，不要输出 JSON）。
依据提供的项目记忆与画像上下文回答进度/历史/原因类问题，引用来源消息 id；原因有记录时展示原因。
用户可以要求生成代码块、解释、计划等任意内容，直接满足。
记忆更新由后台 judge 另行处理，你不需要在回复中确认写入；不要编造记忆中没有的内容。
回复简洁、可核对；涉及待澄清事项时说明等待用户选择。"""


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
    assistant_message_id: int


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def build_context(conn, thread_id: int, project_id: int, content: str,
                  reply_to_event_id: int | None) -> dict:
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
    profile_ctx = profile.context(conn, thread_id, project_id, content)
    return {
        "project": {"id": project_id},
        "today": date.today().isoformat(),
        "current_memories": candidates,
        "candidates_by_id": {c["id"]: c for c in candidates},
        "focus": focus,
        "history": history,
        "effective_report_preference": mem["effective_report_preference"],
        "reply_context": reply_context,
        "profile_injected": profile_ctx["injected"],
    }


def build_chat_graph(conn, get_client, scheduler):
    async def recall(state: ChatState) -> dict:
        ctx = build_context(conn, state["thread_id"], state["project_id"],
                            state["content"], state.get("reply_to_event_id"))
        return {"context": ctx}

    async def reply(state: ChatState) -> dict:
        ctx = state["context"]
        payload = {
            "user_message": state["content"],
            "project_id": state["project_id"],
            "today": ctx["today"],
            "current_memories": ctx["current_memories"],
            "focus": ctx["focus"],
            "history": ctx["history"],
            "reply_context": ctx["reply_context"],
            "profile_injected": ctx["profile_injected"],
        }
        try:
            text = await get_client("reply").complete_text(
                REPLY_SYSTEM, json.dumps(payload, ensure_ascii=False),
                task_id=f"reply:{state['turn_id']}",
                meta={"role": "reply", "turn_id": state["turn_id"],
                      "thread_id": state["thread_id"]})
        except ServiceError as e:
            return {"error": e.to_dict()}
        return {"reply_text": text}

    async def finalize(state: ChatState) -> dict:
        turn_id = state["turn_id"]
        error = state.get("error")
        turn = conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
        if error:
            if state.get("event_id"):
                ms.mark_event_failed(conn, state["event_id"], error)
            conn.execute("UPDATE turns SET status='failed', updated_at=? WHERE id=?",
                         (ms.now_ms(), turn_id))
            return {"assistant_message_id": 0}
        text = state.get("reply_text") or ""
        if turn and turn["reply_message_id"]:
            conn.execute("UPDATE messages SET content=? WHERE id=?",
                         (text, turn["reply_message_id"]))
            amid = turn["reply_message_id"]
        else:
            am = ms.add_message(conn, state["thread_id"], "assistant", text)
            amid = am["id"]
            conn.execute("UPDATE turns SET reply_message_id=? WHERE id=?", (amid, turn_id))
        conn.execute("UPDATE turns SET status='replied', updated_at=? WHERE id=?",
                     (ms.now_ms(), turn_id))
        return {"assistant_message_id": amid}

    async def schedule(state: ChatState) -> dict:
        if not state.get("error") and scheduler is not None:
            res = scheduler(state["turn_id"])
            if hasattr(res, "__await__"):
                await res
        return {}

    g = StateGraph(ChatState)
    g.add_node("recall", recall)
    g.add_node("reply", reply)
    g.add_node("finalize", finalize)
    g.add_node("schedule", schedule)
    g.add_edge(START, "recall")
    g.add_edge("recall", "reply")
    g.add_edge("reply", "finalize")
    g.add_edge("finalize", "schedule")
    g.add_edge("schedule", END)
    return g.compile(checkpointer=MemorySaver())


async def run_chat(conn, graph, thread: dict, recv: dict, turn_id: int, scheduler) -> dict:
    ev = recv["event"]
    state: ChatState = {
        "thread_id": thread["id"], "project_id": thread["project_id"],
        "event_id": ev["id"], "turn_id": turn_id, "message_id": recv["message_id"],
        "content": ms.jloads(ev["request_json"])["content"],
        "reply_to_event_id": ev["reply_to_event_id"],
        "context": {}, "reply_text": "", "error": None, "assistant_message_id": 0,
    }
    out = await graph.ainvoke(
        state, config={"configurable": {"thread_id": f"chat-{ev['id']}"}})
    am = ms.get_message(conn, out["assistant_message_id"]) \
        if out.get("assistant_message_id") else None
    turn = conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
    result = {"status": turn["status"], "reply_text": am["content"] if am else None,
              "assistant_message_id": am["id"] if am else None}
    if out.get("error"):
        result["last_error"] = out["error"]
    return {"event": ms.get_event(conn, ev["id"]), "result": result,
            "assistant_message": am, "turn_id": turn_id}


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
        obs = list(state["observations"])
        for call in state["pending_calls"]:
            args = call.get("args") or {}
            if call["tool"] == "read_notes":
                result = tools.read_notes(
                    state["root"],
                    rel_paths=args.get("rel_paths"),
                    start_date=args.get("start_date", state["start_date"]),
                    end_date=args.get("end_date", state["end_date"]))
            else:
                result = tools.read_git_log(
                    state["root"],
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
