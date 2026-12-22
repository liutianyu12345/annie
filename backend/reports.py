"""报告运行：主 Agent 加载周报 Skill，委托资料 Agent，校验引用并导出 Markdown。

状态：queued / running / succeeded / failed。
同一 request_id 复用运行记录与目标路径；中断的运行标记为可重试失败。
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime
from pathlib import Path
from typing import TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sse_starlette.sse import EventSourceResponse

from . import memory_service as ms
from . import tools
from .agents import build_evidence_pool, run_evidence
from .errors import ServiceError
from .schemas import ReportDraft, ReportRequest

PLACEHOLDER = "该时段暂无可核对事项"
DEFAULT_SECTIONS = ["已完成", "阻塞", "下一步"]
STEPS = [("read_memory", "读取记忆"), ("gather_evidence", "查找资料"),
         ("draft", "生成草稿"), ("validate_refs", "校验引用"), ("export", "导出文件")]
TYPE_ZH = {"note": "笔记", "git": "Git 提交", "memory": "记忆版本", "message": "聊天消息"}

REPORT_SYSTEM = """你是 Continuum 的主 Agent，正在按周报 Skill 生成项目周报草稿。
只输出 JSON：
{"title": 可选, "summary": 可选的一段总结,
 "sections": [{"title": 栏目名, "entries": [{"text": 结论, "source_ids": [来源ID]}],
               "gap_note": 可选的资料缺口说明}]}

规则：
1. sections 的栏目名称与顺序必须与输入 sections 完全一致。
2. 每项结论的 source_ids 只能使用证据池 pool 中的 id（ev*、mem:<item_id>:<version>、msg:<id>），不得编造。
3. 完成日期优先取记忆快照中任务的 completed_on；缺少日期但在当周记录的完成事项，text 中标注“本周记录，完成日期待确认”。
4. 某栏目没有可核对事项时，entries 用 [{"text": "该时段暂无可核对事项", "source_ids": []}]，并在 gap_note 说明缺口或可用来源。
5. 资料不足的栏目用 gap_note 写明缺口；不要编造进展。
6. 结论用中文，简洁、可核对。"""


def _initial_steps() -> list[dict]:
    return [{"name": n, "label": lb, "status": "pending", "detail": "", "at": None}
            for n, lb in STEPS]


def _run_public(row: dict) -> dict:
    out = dict(row)
    out["steps"] = ms.jloads(row["steps_json"]) or []
    out["source_refs"] = ms.jloads(row["source_refs_json"]) or []
    out.pop("steps_json", None)
    out.pop("source_refs_json", None)
    return out


def recover_interrupted_runs(conn) -> int:
    """应用启动时把 queued/running 的运行标记为可重试失败。"""
    now = ms.now_ms()
    rows = conn.execute(
        "SELECT * FROM report_runs WHERE status IN ('queued','running')").fetchall()
    for row in rows:
        steps = ms.jloads(row["steps_json"]) or []
        for s in steps:
            if s["status"] in ("pending", "running"):
                s["status"] = "failed"
                s["detail"] = "应用中断，运行未完成"
                s["at"] = now
        conn.execute(
            """UPDATE report_runs SET status='failed', error_code='interrupted',
                   steps_json=?, updated_at=? WHERE id=?""",
            (ms.jdumps(steps), now, row["id"]))
    return len(rows)


def render_report(template: str, *, project_name: str, run_id: int,
                  start_date: str, end_date: str, draft: dict,
                  pool: list[dict], gaps: list[str]) -> str:
    from datetime import timedelta
    end_display = (date.fromisoformat(end_date) - timedelta(days=1)).isoformat()
    used_ids = {sid for sec in draft["sections"] for e in sec["entries"]
                for sid in e.get("source_ids", [])}
    sections_md = []
    for sec in draft["sections"]:
        lines = [f"## {sec['title']}", ""]
        if sec["entries"]:
            for e in sec["entries"]:
                if e.get("source_ids"):
                    lines.append(f"- {e['text']}（来源：{', '.join(e['source_ids'])}）")
                else:
                    lines.append(f"- {e['text']}")
        else:
            lines.append(f"- {PLACEHOLDER}")
        if sec.get("gap_note"):
            lines.append("")
            lines.append(f"> 资料缺口：{sec['gap_note']}")
        sections_md.append("\n".join(lines))
    sources_md = []
    for e in pool:
        if e["id"] not in used_ids:
            continue
        excerpt = (e.get("excerpt") or "").splitlines()[0][:80]
        sources_md.append(
            f"- `{e['id']}` · {TYPE_ZH.get(e['type'], e['type'])} · {e['ref']}"
            f" · {e.get('date') or '日期未知'} · {excerpt}")
    gaps_md = "\n".join(f"- {g}" for g in gaps) if gaps else "无已识别的资料缺口。"
    replacements = {
        "{project_name}": project_name,
        "{start_display}": start_date,
        "{end_display}": end_display,
        "{start_date}": start_date,
        "{end_date}": end_date,
        "{generated_at}": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "{run_id}": str(run_id),
        "{summary}": draft.get("summary") or "",
        "{sections}": "\n\n".join(sections_md),
        "{sources}": "\n".join(sources_md) if sources_md else "（本次报告未引用来源）",
        "{gaps}": gaps_md,
    }
    text = template
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text


class ReportManager:
    def __init__(self, conn, registry, skills, exports_dir: str | Path):
        self.conn = conn
        self.registry = registry
        self.skills = skills
        self.exports_dir = Path(exports_dir)
        self._tasks: dict[int, asyncio.Task] = {}
        self._subscribers: dict[int, list[asyncio.Queue]] = {}

    # ----- 进度事件 -----
    def subscribe(self, run_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(run_id, []).append(q)
        return q

    def unsubscribe(self, run_id: int, q: asyncio.Queue):
        lst = self._subscribers.get(run_id, [])
        if q in lst:
            lst.remove(q)

    def publish(self, run_id: int, event: dict):
        for q in self._subscribers.get(run_id, []):
            q.put_nowait(event)

    # ----- 运行记录 -----
    def get_run(self, run_id: int) -> dict:
        row = self.conn.execute("SELECT * FROM report_runs WHERE id=?",
                                (run_id,)).fetchone()
        if not row:
            raise ServiceError("not_found", "报告运行不存在", 404)
        return _run_public(dict(row))

    def list_runs(self, project_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM report_runs WHERE project_id=? ORDER BY id DESC",
            (project_id,)).fetchall()
        return [_run_public(dict(r)) for r in rows]

    def set_step(self, run_id: int, name: str, status: str, detail: str = ""):
        run = self.get_run(run_id)
        steps = run["steps"]
        for s in steps:
            if s["name"] == name:
                s["status"] = status
                s["detail"] = detail
                s["at"] = ms.now_ms()
        self.conn.execute(
            "UPDATE report_runs SET steps_json=?, updated_at=? WHERE id=?",
            (ms.jdumps(steps), ms.now_ms(), run_id))
        self.publish(run_id, {"type": "step", "run_id": run_id, "step": name,
                              "status": status, "detail": detail})

    def _fail(self, run_id: int, code: str, message: str):
        run = self.get_run(run_id)
        steps = run["steps"]
        marked = any(s["status"] == "failed" for s in steps)
        for s in steps:
            if s["status"] == "running":
                s["status"] = "failed"
                s["detail"] = message
                s["at"] = ms.now_ms()
                marked = True
                break
        if not marked:
            for s in steps:
                if s["status"] == "pending":
                    s["status"] = "failed"
                    s["detail"] = message
                    s["at"] = ms.now_ms()
                    break
        self.conn.execute(
            """UPDATE report_runs SET status='failed', error_code=?, steps_json=?,
                   updated_at=? WHERE id=?""",
            (code, ms.jdumps(steps), ms.now_ms(), run_id))
        self.publish(run_id, {"type": "done", "run": self.get_run(run_id)})

    async def start_run(self, project_id: int, request_id: str,
                        start_date: str, end_date: str) -> dict:
        project = ms.get_project(self.conn, project_id)
        if start_date >= end_date:
            raise ServiceError("validation_error", "日期范围不合法：上界必须晚于开始日期")
        row = self.conn.execute(
            "SELECT * FROM report_runs WHERE request_id=?", (request_id,)).fetchone()
        if row:
            if (row["project_id"] != project_id or row["start_date"] != start_date
                    or row["end_date"] != end_date):
                raise ServiceError("request_conflict", "同一请求标识对应不同输入", 409)
            if row["status"] == "succeeded":
                return _run_public(dict(row))  # 已有成功结果直接复用
            if row["status"] in ("queued", "running") and row["id"] in self._tasks:
                return _run_public(dict(row))  # 正在执行
            run_id = row["id"]
            self.conn.execute(
                """UPDATE report_runs SET status='queued', error_code=NULL,
                       steps_json=?, updated_at=? WHERE id=?""",
                (ms.jdumps(_initial_steps()), ms.now_ms(), run_id))
        else:
            cur = self.conn.execute(
                """INSERT INTO report_runs(request_id, project_id, start_date, end_date,
                       status, steps_json, created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (request_id, project_id, start_date, end_date, "queued",
                 ms.jdumps(_initial_steps()), ms.now_ms(), ms.now_ms()))
            run_id = cur.lastrowid
        self._launch(run_id)
        return self.get_run(run_id)

    def _launch(self, run_id: int):
        self._tasks[run_id] = asyncio.create_task(self._execute(run_id))

    async def _execute(self, run_id: int):
        try:
            self.conn.execute(
                "UPDATE report_runs SET status='running', updated_at=? WHERE id=?",
                (ms.now_ms(), run_id))
            self.publish(run_id, {"type": "status", "run_id": run_id, "status": "running"})
            graph = build_report_graph(self)
            run = self.get_run(run_id)
            project = ms.get_project(self.conn, run["project_id"])
            state: ReportState = {
                "run_id": run_id, "project_id": run["project_id"],
                "project_name": project["name"], "root": project["root_path"],
                "start_date": run["start_date"], "end_date": run["end_date"],
                "snapshot": {}, "sections": [], "pool": [], "gaps": [], "draft": {},
            }
            await graph.ainvoke(
                state, config={"configurable": {"thread_id": f"report-{run_id}"}})
        except ServiceError as e:
            self._fail(run_id, e.code, e.message)
        except Exception as e:  # 未预期错误也保留可重试状态
            self._fail(run_id, "model_unavailable", f"运行异常：{e}")
        finally:
            self._tasks.pop(run_id, None)


class ReportState(TypedDict, total=False):
    run_id: int
    project_id: int
    project_name: str
    root: str
    start_date: str
    end_date: str
    snapshot: dict
    sections: list
    pool: list
    gaps: list
    draft: dict
    template: str


def build_report_graph(m: ReportManager):
    conn, skills = m.conn, m.skills

    async def snapshot(state: ReportState) -> dict:
        m.set_step(state["run_id"], "read_memory", "running")
        snap = ms.list_memories(conn, state["project_id"])
        pref = snap["effective_report_preference"]
        sections = pref["value"]["sections"] if pref else list(DEFAULT_SECTIONS)
        m.set_step(state["run_id"], "read_memory", "succeeded",
                   f"{len(snap['items'])} 条有效记忆")
        return {"snapshot": snap, "sections": sections}

    async def evidence(state: ReportState) -> dict:
        m.set_step(state["run_id"], "gather_evidence", "running")
        result = await run_evidence(
            m.registry.client_for("report_evidence"),
            state["root"], state["start_date"], state["end_date"],
            goal="为周报取证：任务进展、决定与变更的笔记和 Git 证据",
            meta={"role": "report_evidence", "run_id": state["run_id"]})
        pool, gaps = build_evidence_pool(result["observations"], state["snapshot"])
        gaps = list(dict.fromkeys(gaps + result["gaps"]))
        m.set_step(state["run_id"], "gather_evidence", "succeeded",
                   f"{len(pool)} 条可用证据，{len(gaps)} 项缺口")
        return {"pool": pool, "gaps": gaps}

    async def draft(state: ReportState) -> dict:
        m.set_step(state["run_id"], "draft", "running")
        skill = skills.load("weekly-report")
        template = skills.load_asset("weekly-report", "assets/template.md")
        payload = {
            "project": {"id": state["project_id"], "name": state["project_name"]},
            "start_date": state["start_date"], "end_date": state["end_date"],
            "sections": state["sections"],
            "memory_snapshot": state["snapshot"]["items"],
            "pool": state["pool"], "gaps": state["gaps"],
        }
        try:
            raw = await m.registry.client_for("report_draft").complete_json(
                REPORT_SYSTEM + "\n\n# 周报 Skill 正文\n" + skill["body"],
                json.dumps(payload, ensure_ascii=False),
                task_id=f"report:{state['run_id']}",
                meta={"role": "report_draft", "run_id": state["run_id"]})
        except ServiceError as e:
            m.set_step(state["run_id"], "draft", "failed", e.message)
            raise
        try:
            d = ReportDraft.model_validate(raw)
        except ValidationError:
            m.set_step(state["run_id"], "draft", "failed", "模型输出无法校验")
            raise ServiceError("invalid_output", "这次没有得到可提交的报告草稿，请重试。",
                               502, retryable=True)
        m.set_step(state["run_id"], "draft", "succeeded")
        return {"draft": d.model_dump(), "template": template}

    async def validate(state: ReportState) -> dict:
        m.set_step(state["run_id"], "validate_refs", "running")
        d = state["draft"]
        titles = [s["title"] for s in d["sections"]]
        if titles != state["sections"]:
            m.set_step(state["run_id"], "validate_refs", "failed", "栏目与周报偏好不一致")
            raise ServiceError("invalid_reference", "报告栏目与有效周报偏好不一致，请重试。",
                               502, retryable=True)
        ids = {e["id"] for e in state["pool"]}
        for sec in d["sections"]:
            for e in sec["entries"]:
                if e["text"] == PLACEHOLDER and not e["source_ids"]:
                    continue
                if not e["source_ids"]:
                    m.set_step(state["run_id"], "validate_refs", "failed", "结论缺少来源")
                    raise ServiceError("invalid_reference",
                                       f"栏目「{sec['title']}」存在缺少来源的结论。",
                                       502, retryable=True)
                for sid in e["source_ids"]:
                    if sid not in ids:
                        m.set_step(state["run_id"], "validate_refs", "failed",
                                   f"无效引用 {sid}")
                        raise ServiceError("invalid_reference",
                                           f"结论引用了本次运行不存在的来源：{sid}",
                                           502, retryable=True)
        m.set_step(state["run_id"], "validate_refs", "succeeded")
        return {}

    async def export(state: ReportState) -> dict:
        m.set_step(state["run_id"], "export", "running")
        md = render_report(
            state["template"], project_name=state["project_name"],
            run_id=state["run_id"], start_date=state["start_date"],
            end_date=state["end_date"], draft=state["draft"],
            pool=state["pool"], gaps=state["gaps"])
        try:
            path = await asyncio.to_thread(tools.export_report, m.exports_dir,
                                           state["project_id"], state["run_id"], md)
        except ServiceError as e:
            m.set_step(state["run_id"], "export", "failed", e.message)
            raise
        # 原子提交：导出步骤、succeeded、result_path 与引用一次写入
        now = ms.now_ms()
        run = m.get_run(state["run_id"])
        steps = run["steps"]
        for s in steps:
            if s["name"] == "export":
                s.update({"status": "succeeded", "detail": path, "at": now})
        m.conn.execute(
            """UPDATE report_runs SET status='succeeded', result_path=?,
                   source_refs_json=?, error_code=NULL, steps_json=?, updated_at=?
               WHERE id=?""",
            (path, ms.jdumps(state["pool"]), ms.jdumps(steps), now, state["run_id"]))
        m.publish(state["run_id"], {"type": "step", "run_id": state["run_id"],
                                    "step": "export", "status": "succeeded",
                                    "detail": path})
        m.publish(state["run_id"], {"type": "done", "run": m.get_run(state["run_id"])})
        return {}

    g = StateGraph(ReportState)
    g.add_node("snapshot", snapshot)
    g.add_node("evidence", evidence)
    g.add_node("draft", draft)
    g.add_node("validate", validate)
    g.add_node("export", export)
    g.add_edge(START, "snapshot")
    g.add_edge("snapshot", "evidence")
    g.add_edge("evidence", "draft")
    g.add_edge("draft", "validate")
    g.add_edge("validate", "export")
    g.add_edge("export", END)
    return g.compile()


# ---------- 接口 ----------

router = APIRouter()


def _mgr(request: Request) -> ReportManager:
    return request.app.state.report_manager


@router.post("/api/projects/{project_id}/reports", status_code=202)
async def start_report(request: Request, project_id: int, body: ReportRequest):
    return await _mgr(request).start_run(
        project_id, body.request_id, body.start_date.isoformat(),
        body.end_date.isoformat())


@router.get("/api/projects/{project_id}/reports")
async def list_reports(request: Request, project_id: int):
    ms.get_project(request.app.state.conn, project_id)
    return {"runs": _mgr(request).list_runs(project_id)}


@router.get("/api/projects/{project_id}/reports/preview")
async def preview_report(request: Request, project_id: int, start_date: date, end_date: date):
    if start_date >= end_date:
        raise ServiceError("validation_error", "周报日期范围不合法")
    conn = request.app.state.conn
    project = ms.get_project(conn, project_id)
    tasks = [item for item in ms.list_memories(conn, project_id)["items"]
             if item["kind"] == "task" and item["value"]["status"] != "cancelled"]
    start, end = start_date.isoformat(), end_date.isoformat()
    completed_in_range = sum(
        item["value"]["status"] == "done" and item["value"].get("completed_on") is not None
        and start <= item["value"]["completed_on"] < end
        for item in tasks
    )
    root = project["root_path"]
    date_args = {"start_date": start, "end_date": end}
    notes, git = await asyncio.gather(
        asyncio.to_thread(tools.read_notes, root, excerpt_lines=0, **date_args),
        asyncio.to_thread(tools.read_git_log, root, **date_args),
        return_exceptions=True,
    )
    issues = []
    for result in (notes, git):
        if isinstance(result, dict):
            issues.extend(result["gaps"])
    return {
        "active_tasks": sum(item["value"]["status"] != "done" for item in tasks),
        "completed_in_range": completed_in_range,
        "notes": len(notes["notes"]) if isinstance(notes, dict) else None,
        "commits": len(git["commits"]) if isinstance(git, dict) else None,
        "gaps": issues,
    }


@router.get("/api/runs/{run_id}")
async def get_run(request: Request, run_id: int):
    return _mgr(request).get_run(run_id)


@router.get("/api/runs/{run_id}/file")
async def get_run_file(request: Request, run_id: int):
    run = _mgr(request).get_run(run_id)

    def _read():
        if not run["result_path"] or not Path(run["result_path"]).is_file():
            raise ServiceError("not_found", "报告文件不存在", 404)
        return Path(run["result_path"]).read_text(encoding="utf-8")

    return {"path": run["result_path"], "markdown": await asyncio.to_thread(_read)}


@router.patch("/api/runs/{run_id}")
async def patch_run(request: Request, run_id: int, body: dict | None = None):
    m = _mgr(request)
    run = m.get_run(run_id)
    title = (body or {}).get("title")
    if title is not None:
        title = str(title).strip()[:120] or None
        m.conn.execute("UPDATE report_runs SET title=?, updated_at=? WHERE id=?",
                       (title, ms.now_ms(), run_id))
    return m.get_run(run_id)


@router.delete("/api/runs/{run_id}", status_code=204)
async def delete_run(request: Request, run_id: int):
    m = _mgr(request)
    run = m.get_run(run_id)
    path = run.get("result_path")
    m.conn.execute("DELETE FROM report_runs WHERE id=?", (run_id,))
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
    return JSONResponse(status_code=204, content=None)


@router.patch("/api/runs/{run_id}/file")
async def edit_run_file(request: Request, run_id: int, body: dict | None = None):
    m = _mgr(request)
    run = m.get_run(run_id)
    if not run.get("result_path") or not Path(run["result_path"]).is_file():
        raise ServiceError("not_found", "报告文件不存在", 404)
    markdown = (body or {}).get("markdown")
    if not isinstance(markdown, str) or not markdown.strip():
        raise ServiceError("validation_error", "报告内容不能为空")

    def _write():
        Path(run["result_path"]).write_text(markdown, encoding="utf-8")

    await asyncio.to_thread(_write)
    m.conn.execute("UPDATE report_runs SET updated_at=? WHERE id=?",
                   (ms.now_ms(), run_id))
    return {"path": run["result_path"], "markdown": markdown}


@router.get("/api/runs/{run_id}/events")
async def run_events(request: Request, run_id: int):
    m = _mgr(request)
    m.get_run(run_id)  # 404 检查

    async def gen():
        q = m.subscribe(run_id)
        try:
            run = m.get_run(run_id)
            yield {"event": "snapshot", "data": json.dumps(run, ensure_ascii=False)}
            if run["status"] in ("succeeded", "failed"):
                return
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                yield {"event": ev.get("type", "message"),
                       "data": json.dumps(ev, ensure_ascii=False)}
                if ev.get("type") == "done":
                    return
        finally:
            m.unsubscribe(run_id, q)

    return EventSourceResponse(gen())
