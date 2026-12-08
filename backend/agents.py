"""LangGraph 编排：主 Agent 聊天链路（召回→生成→校验→提交→落库）。

检查点只负责当前会话的执行状态；长期记忆以 SQLite 有效版本为准。
模型调用在数据库事务之外；提交由记忆服务在写事务内完成。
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
from .errors import ServiceError
from .memory_service import FOCUS_ELIGIBLE_STATUSES
from .schemas import ChatModelOutput

STATUS_ZH = {"todo": "待办", "doing": "进行中", "blocked": "阻塞",
             "done": "已完成", "cancelled": "已取消"}

SYSTEM_PROMPT = """你是 Continuum（本地个人 Agent 助手）的主 Agent，负责接续个人项目进度并维护跨会话记忆。
只输出一个 JSON 对象，格式：
{"reply_text": "给用户的中文回复", "updates": [...], "clarification": null 或对象}

updates 元素格式：
{"kind": "task|focus|decision|report_preference",
 "item_id": 已有候选条目的 id（新建时省略）,
 "item_key": 新建条目的稳定键（命中候选时省略）,
 "value": 该类型的字段, "evidence": "用户原话中的连续片段",
 "scope": "project" 或 "personal"}

字段约定：
- task.value: {"title", "status": todo|doing|blocked|done|cancelled,
  "completed_on": "YYYY-MM-DD"（仅用户明确给出完成日期时）, "due_on": 可选}
- focus.value: {"task_id": 任务条目 id 或 null}；引用同一条消息里新建的任务时可用
  {"task_key": "任务键"}，系统会解析为 id。focus 固定键 current。
- decision.value: {"text", "reason"（用户给出理由时）}
- report_preference.value: {"sections": [有序栏目], "notes": 可选}；固定键 weekly。
  用户明确指向所有项目时 scope="personal"，否则 "project"。

规则：
1. 只提取用户明确表达的任务、状态变更、决定和周报偏好；“可能会/打算考虑”的临时设想不提取，保留在对话里讨论。
2. evidence 必须是用户消息原文中的连续片段，逐字引用。
3. 完成任务或取消任务时不要自行清空 focus，系统会自动处理；用户明确指定新优先事项时输出 focus 更新（新任务先输出 task 更新）。
4. 对象不明确（例如多个候选都匹配“导出”）时：能独立确认的更新照常放入 updates，同时给出 clarification：
   {"question": "一个具体的中文问题", "options": [{"item_id": 候选id, "label": "候选名称"}], "kind": "focus_target"}
5. 回答进度/历史类问题时 updates 为空数组，reply_text 依据 current_memories 与 history 作答；
   历史问题按当时有效版本回答，并引用来源消息 id（如“消息#12”）。原因有记录时展示 reason。
6. 补答场景（reply_context 非空）：根据用户选择输出对应的 focus 或 task 更新；若目标状态已变化不适合，输出新的 clarification 说明最新情况。
7. reply_text 简洁说明做了什么、引用了哪些来源；不要编造记忆中没有的内容。"""


class ChatState(TypedDict, total=False):
    thread_id: int
    project_id: int
    event_id: int
    message_id: int
    content: str
    reply_to_event_id: int | None
    context: dict
    raw: dict
    changes: list
    clarification: dict | None
    reply_text: str
    result: dict
    error: dict | None
    assistant_message_id: int


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def build_context(conn, project_id: int, reply_to_event_id: int | None) -> dict:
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
        reply_context = {
            "original_event_id": orig["id"],
            "question": ores.get("clarification"),
            "original_message": (ores.get("clarification") or {}),
        }
        if orig["source_message_id"]:
            om = ms.get_message(conn, orig["source_message_id"])
            reply_context["original_user_message"] = om["content"]
    focus = next((c for c in candidates if c["kind"] == "focus"), None)
    return {
        "project": {"id": project_id},
        "today": date.today().isoformat(),
        "current_memories": candidates,
        "candidates_by_id": {c["id"]: c for c in candidates},
        "focus": focus,
        "history": history,
        "effective_report_preference": mem["effective_report_preference"],
        "reply_context": reply_context,
    }


def build_chat_graph(conn, client):
    async def recall(state: ChatState) -> dict:
        ctx = build_context(conn, state["project_id"], state.get("reply_to_event_id"))
        return {"context": ctx}

    async def generate(state: ChatState) -> dict:
        ctx = state["context"]
        payload = {
            "user_message": state["content"],
            "project_id": state["project_id"],
            "today": ctx["today"],
            "current_memories": ctx["current_memories"],
            "focus": ctx["focus"],
            "history": ctx["history"],
            "reply_context": ctx["reply_context"],
        }
        try:
            raw = await client.complete_json(
                SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False),
                task_id=f"chat:{state['event_id']}")
        except ServiceError as e:
            return {"error": e.to_dict()}
        return {"raw": raw}

    async def validate(state: ChatState) -> dict:
        try:
            out = ChatModelOutput.model_validate(state["raw"])
        except ValidationError:
            return {"error": {"code": "invalid_output",
                              "message": "这次没有得到可提交的更新或报告，请重试或在记忆面板手动编辑。",
                              "retryable": True}}
        ctx = state["context"]
        by_id = ctx["candidates_by_id"]
        content_norm = _strip_ws(state["content"])
        changes = []
        for u in out.updates:
            if u.evidence and _strip_ws(u.evidence) not in content_norm:
                return {"error": {"code": "invalid_output",
                                  "message": "模型给出的依据不在用户原话中，已拒绝本次写入，请重试。",
                                  "retryable": True}}
            if u.item_id is not None and u.item_id not in by_id:
                return {"error": {"code": "invalid_output",
                                  "message": "模型引用了不属于当前项目的候选条目，已拒绝本次写入。",
                                  "retryable": True}}
            if u.scope == "personal" and u.kind != "report_preference":
                return {"error": {"code": "invalid_output",
                                  "message": "只有周报偏好支持个人作用范围。",
                                  "retryable": True}}
            changes.append({"kind": u.kind, "item_id": u.item_id, "item_key": u.item_key,
                            "value": u.value, "scope": u.scope, "evidence": u.evidence})
        clarification = out.clarification.model_dump() if out.clarification else None
        # 优先事项预检：目标状态已变化时，改为追问并提供最新情况
        for ch in list(changes):
            if ch["kind"] != "focus":
                continue
            tid = (ch.get("value") or {}).get("task_id")
            if tid is None:
                continue  # task_key 引用或清空，由提交事务解析校验
            task = by_id.get(tid)
            if not task or task["kind"] != "task":
                return {"error": {"code": "invalid_output",
                                  "message": "优先事项指向的任务不在当前项目候选中。",
                                  "retryable": True}}
            status = task["value"].get("status")
            if status not in FOCUS_ELIGIBLE_STATUSES:
                changes.remove(ch)
                options = [{"item_id": c["id"], "label": c["value"]["title"]}
                           for c in ctx["current_memories"]
                           if c["kind"] == "task"
                           and c["value"].get("status") in FOCUS_ELIGIBLE_STATUSES]
                clarification = {
                    "question": f"「{task['value']['title']}」当前为{STATUS_ZH.get(status, status)}，"
                                f"不能作为优先事项。要改为其他任务吗？",
                    "options": options, "kind": "focus_target",
                }
        return {"changes": changes, "clarification": clarification,
                "reply_text": out.reply_text}

    async def commit(state: ChatState) -> dict:
        try:
            result = ms.commit_changes(
                conn, state["event_id"], state["project_id"], state["changes"],
                reply_text=state["reply_text"], clarification=state["clarification"])
        except ServiceError as e:
            return {"error": e.to_dict()}
        # 补答成功：关闭原澄清事件
        if state.get("reply_to_event_id") and result["status"] in ("applied", "noop"):
            ms.resolve_original(conn, state["reply_to_event_id"], state["event_id"])
            result["resolved_event_id"] = state["reply_to_event_id"]
        return {"result": result}

    async def finalize(state: ChatState) -> dict:
        event_id = state["event_id"]
        error = state.get("error")
        if error:
            ms.mark_event_failed(conn, event_id, error)
            text = error.get("message", "模型调用失败") + "（可重试原请求）"
            ev = ms.get_event(conn, event_id)
            res = ms.jloads(ev["result_json"]) or {}
        else:
            res = dict(state["result"])
            text = res.get("reply_text") or "已处理。"
        am = ms.add_message(conn, state["thread_id"], "assistant", text)
        res["assistant_message_id"] = am["id"]
        with ms.transaction(conn):
            conn.execute("UPDATE memory_events SET result_json=? WHERE id=?",
                         (ms.jdumps(res), event_id))
        return {"result": res, "assistant_message_id": am["id"]}

    g = StateGraph(ChatState)
    g.add_node("recall", recall)
    g.add_node("generate", generate)
    g.add_node("validate", validate)
    g.add_node("commit", commit)
    g.add_node("finalize", finalize)
    g.add_edge(START, "recall")
    g.add_edge("recall", "generate")
    g.add_conditional_edges("generate",
                            lambda s: "finalize" if s.get("error") else "validate")
    g.add_conditional_edges("validate",
                            lambda s: "finalize" if s.get("error") else "commit")
    g.add_edge("commit", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=MemorySaver())


async def run_chat(conn, graph, thread: dict, recv: dict) -> dict:
    """执行一次聊天事件（含 pending 重试）。返回事件、结果与助手消息。"""
    ev = recv["event"]
    state: ChatState = {
        "thread_id": thread["id"], "project_id": thread["project_id"],
        "event_id": ev["id"], "message_id": recv["message_id"],
        "content": ms.jloads(ev["request_json"])["content"],
        "reply_to_event_id": ev["reply_to_event_id"],
        "context": {}, "raw": {}, "changes": [], "clarification": None,
        "reply_text": "", "result": {}, "error": None, "assistant_message_id": 0,
    }
    out = await graph.ainvoke(
        state, config={"configurable": {"thread_id": f"chat-{ev['id']}"}})
    res = out["result"]
    am = ms.get_message(conn, out["assistant_message_id"])
    return {"event": ms.get_event(conn, ev["id"]), "result": res, "assistant_message": am}


# ---------- 资料 Agent ----------

EVIDENCE_SYSTEM = """你是 Continuum 的资料 Agent，负责在项目目录内为周报取证。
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


def build_evidence_graph(client):
    from . import tools
    from .schemas import EvidencePlan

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
                task_id="evidence")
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
                       goal: str) -> dict:
    """运行资料 Agent，返回 observations、agent 挑选的 evidence 与 gaps。"""
    graph = build_evidence_graph(client)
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
    """把工具观察与记忆快照整理成证据池（引用校验的权威来源）。"""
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
    # 去重（同一消息可能被多个版本引用）
    seen, uniq = set(), []
    for e in pool:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        uniq.append(e)
    return uniq, list(dict.fromkeys(gaps))
