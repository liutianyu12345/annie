"""阶段三验收：周报生成、引用校验、运行重试、SSE 进度（AC-04 / AC-05 / AC-06）。

注意：报告后台任务与提交、轮询必须在同一事件循环内执行。
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

import httpx
import pytest

from backend import memory_service as ms
from backend import tools
from backend.errors import ServiceError
from backend.main import create_app
from backend.reports import recover_interrupted_runs
from fakes import FakeModelClient
from sample_project import make_sample_project

START, END = "2026-12-01", "2026-12-08"


def rid():
    return str(uuid.uuid4())


def run(coro):
    return asyncio.run(coro)


PLAN1 = {"tool_calls": [{"tool": "read_notes", "args": {}},
                        {"tool": "read_git_log", "args": {}}], "done": False}


def plan2(payload):
    gaps = []
    for o in payload["observations"]:
        gaps.extend(o["result"].get("gaps", []))
    return {"done": True, "evidence": [], "gaps": gaps}


def draft_fn(payload):
    pool = payload["pool"]
    ids = [e["id"] for e in pool]
    note_ids = [e["id"] for e in pool if e["type"] == "note"]
    mem_ids = [e["id"] for e in pool if e["type"] == "memory"]
    sections = []
    for title in payload["sections"]:
        if not ids:
            entries = [{"text": "该时段暂无可核对事项", "source_ids": []}]
            gap = "范围内没有可核对的笔记、提交或记忆"
        elif title == "已完成":
            entries = [{"text": "登录已完成（2026-12-02）。",
                        "source_ids": (mem_ids or note_ids or ids)[:1]}]
            gap = None
        elif title == "下一步":
            entries = [{"text": "继续推进 CSV 导出。",
                        "source_ids": (note_ids or ids)[:1]}]
            gap = None
        else:
            entries = [{"text": "该时段暂无可核对事项", "source_ids": []}]
            gap = None
        sections.append({"title": title, "entries": entries, "gap_note": gap})
    return {"summary": "本周完成登录。", "sections": sections}


def push_report_script(fake):
    fake.push(PLAN1)
    fake.push(plan2)
    fake.push(draft_fn)


@pytest.fixture()
def env(tmp_path):
    fake = FakeModelClient()
    app = create_app(data_dir=tmp_path / "data", model_client=fake)
    return app, fake, tmp_path


def setup(env, *, with_git=True, note_day="2026-12-02",
          commit_days=("2026-12-01", "2026-12-03"), note_name="progress.md",
          seed=True, name="示例项目"):
    app, fake, tmp_path = env
    root = make_sample_project(tmp_path / f"proj-{name}", with_git=with_git,
                               note_day=note_day, commit_days=commit_days,
                               note_name=note_name)

    async def _():
        transport = httpx.ASGITransport(app=app)
        c = httpx.AsyncClient(transport=transport, base_url="http://test")
        p = (await c.post("/api/projects", json={"name": name, "root_path": str(root)})).json()
        if seed:
            conn = app.state.conn
            t = ms.create_thread(conn, p["id"])
            recv = ms.receive_chat(conn, t["id"], "登录完成了，导出格式确定为 CSV", rid())
            ms.commit_changes(conn, recv["event"]["id"], p["id"], [
                {"kind": "task", "item_key": "login",
                 "value": {"title": "登录", "status": "done", "completed_on": "2026-12-02"}},
                {"kind": "task", "item_key": "csv-export",
                 "value": {"title": "CSV 导出", "status": "doing"}},
                {"kind": "decision", "item_key": "fmt",
                 "value": {"text": "导出格式为 CSV", "reason": "表格分析"}},
            ])
        return c, p
    c, p = run(_())
    return c, p, root


async def apost(c, pid, request_id=None, start=START, end=END):
    return await c.post(f"/api/projects/{pid}/reports", json={
        "request_id": request_id or rid(), "start_date": start, "end_date": end})


async def wait_run(c, run_id, timeout=15):
    for _ in range(int(timeout / 0.02)):
        r = (await c.get(f"/api/runs/{run_id}")).json()
        if r["status"] in ("succeeded", "failed"):
            return r
        await asyncio.sleep(0.02)
    raise AssertionError("报告运行超时")


# ---------- AC-04 正常生成 ----------

def test_ac04_report_success_with_citations(env):
    app, fake, tmp = env
    c, p, root = setup(env)
    push_report_script(fake)
    request_id = rid()

    async def _():
        r = await apost(c, p["id"], request_id)
        assert r.status_code == 202
        run_id = r.json()["id"]
        rec = await wait_run(c, run_id)
        assert rec["status"] == "succeeded", rec
        assert rec["error_code"] is None
        steps = {s["name"]: s["status"] for s in rec["steps"]}
        assert all(v == "succeeded" for v in steps.values())
        assert set(steps) == {"read_memory", "gather_evidence", "draft",
                              "validate_refs", "export"}
        path = Path(rec["result_path"])
        assert path == tmp / "data" / "exports" / str(p["id"]) / f"{run_id}.md"
        md = path.read_text(encoding="utf-8")
        assert "2026-12-01" in md and "2026-12-07" in md  # 含结束日的展示范围
        assert "## 已完成" in md and "## 阻塞" in md and "## 下一步" in md
        assert "登录已完成" in md and "来源：" in md
        assert "## 来源" in md and "mem:" in md
        types = {e["type"] for e in rec["source_refs"]}
        assert {"note", "git", "memory"} <= types
        f = (await c.get(f"/api/runs/{run_id}/file")).json()
        assert f["markdown"] == md
        # 重放：复用运行与文件
        r2 = await apost(c, p["id"], request_id)
        assert r2.json()["id"] == run_id and r2.json()["status"] == "succeeded"
        assert len(list(path.parent.iterdir())) == 1
        # 不同输入同请求标识：冲突
        r3 = await apost(c, p["id"], request_id, end="2026-12-09")
        assert r3.status_code == 409
        await c.aclose()
    run(_())


# ---------- 资料缺口 ----------

def test_report_without_git_continues(env):
    app, fake, tmp = env
    c, p, root = setup(env, with_git=False)
    push_report_script(fake)

    async def _():
        r = await apost(c, p["id"])
        rec = await wait_run(c, r.json()["id"])
        assert rec["status"] == "succeeded"
        md = Path(rec["result_path"]).read_text(encoding="utf-8")
        assert "没有 Git 仓库" in md
        assert "登录已完成" in md
        await c.aclose()
    run(_())


def test_report_empty_range_placeholder(env):
    app, fake, tmp = env
    c, p, root = setup(env, note_day="2026-11-02",
                       commit_days=("2026-11-01",), seed=False)
    push_report_script(fake)

    async def _():
        r = await apost(c, p["id"])
        rec = await wait_run(c, r.json()["id"])
        assert rec["status"] == "succeeded"
        md = Path(rec["result_path"]).read_text(encoding="utf-8")
        assert "该时段暂无可核对事项" in md
        assert "## 资料缺口" in md
        await c.aclose()
    run(_())


# ---------- 引用校验与重试 ----------

def test_invalid_reference_fails_then_retry_same_run(env):
    app, fake, tmp = env
    c, p, root = setup(env)

    def bad_draft(payload):
        return {"sections": [{"title": t, "entries": [
            {"text": "无依据结论", "source_ids": ["ev999"]}]}
            for t in payload["sections"]]}
    fake.push(PLAN1)
    fake.push(plan2)
    fake.push(bad_draft)
    request_id = rid()

    async def _():
        r = await apost(c, p["id"], request_id)
        run_id = r.json()["id"]
        rec = await wait_run(c, run_id)
        assert rec["status"] == "failed" and rec["error_code"] == "invalid_reference"
        assert "validate_refs" in [s["name"] for s in rec["steps"]
                                   if s["status"] == "failed"]
        assert rec["result_path"] is None
        push_report_script(fake)
        r2 = await apost(c, p["id"], request_id)
        assert r2.json()["id"] == run_id
        rec2 = await wait_run(c, run_id)
        assert rec2["status"] == "succeeded"
        assert len(list(Path(rec2["result_path"]).parent.iterdir())) == 1
        await c.aclose()
    run(_())


def test_export_failure_retry(env, monkeypatch):
    app, fake, tmp = env
    c, p, root = setup(env)
    push_report_script(fake)
    request_id = rid()

    def broken_export(*a, **kw):
        raise ServiceError("export_failed", "报告生成后未能保存文件", 500, retryable=True)
    monkeypatch.setattr(tools, "export_report", broken_export)

    async def _():
        r = await apost(c, p["id"], request_id)
        run_id = r.json()["id"]
        rec = await wait_run(c, run_id)
        assert rec["status"] == "failed" and rec["error_code"] == "export_failed"
        assert any(s["name"] == "export" and s["status"] == "failed" for s in rec["steps"])
        monkeypatch.undo()
        push_report_script(fake)
        r2 = await apost(c, p["id"], request_id)
        assert r2.json()["id"] == run_id
        rec2 = await wait_run(c, run_id)
        assert rec2["status"] == "succeeded"
        assert Path(rec2["result_path"]).is_file()
        await c.aclose()
    run(_())


def test_model_failure_local_data_available_then_retry(env):
    app, fake, tmp = env
    c, p, root = setup(env)
    fake.push(ServiceError("rate_limited", "模型服务暂时无法完成请求", 503, retryable=True))
    request_id = rid()

    async def _():
        r = await apost(c, p["id"], request_id)
        run_id = r.json()["id"]
        rec = await wait_run(c, run_id)
        assert rec["status"] == "failed" and rec["error_code"] == "rate_limited"
        mem = (await c.get(f"/api/projects/{p['id']}/memories")).json()
        assert len(mem["items"]) == 3
        push_report_script(fake)
        r2 = await apost(c, p["id"], request_id)
        assert r2.json()["id"] == run_id
        rec2 = await wait_run(c, run_id)
        assert rec2["status"] == "succeeded"
        await c.aclose()
    run(_())


# ---------- 中断恢复 ----------

def test_interrupted_run_recovery(env):
    app, fake, tmp = env
    c, p, root = setup(env)
    conn = app.state.conn
    request_id = rid()
    conn.execute(
        """INSERT INTO report_runs(request_id, project_id, start_date, end_date,
               status, steps_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)""",
        (request_id, p["id"], START, END, "running",
         ms.jdumps([{"name": "draft", "label": "生成草稿", "status": "running",
                     "detail": "", "at": None}]), ms.now_ms(), ms.now_ms()))
    run_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    assert recover_interrupted_runs(conn) == 1
    row = conn.execute("SELECT * FROM report_runs WHERE id=?", (run_id,)).fetchone()
    assert row["status"] == "failed" and row["error_code"] == "interrupted"
    push_report_script(fake)

    async def _():
        r = await apost(c, p["id"], request_id)
        assert r.json()["id"] == run_id
        rec = await wait_run(c, run_id)
        assert rec["status"] == "succeeded"
        await c.aclose()
    run(_())


# ---------- AC-06 项目隔离 ----------

def test_ac06_report_isolation(env):
    app, fake, tmp = env
    c, p, root = setup(env, name="项目A")
    root_b = make_sample_project(tmp / "proj-B", note_name="b-notes.md")
    conn = app.state.conn
    pb = ms.create_project(conn, "项目B", str(root_b))
    tb = ms.create_thread(conn, pb["id"])
    recv = ms.receive_chat(conn, tb["id"], "B的决定", rid())
    ms.commit_changes(conn, recv["event"]["id"], pb["id"], [
        {"kind": "decision", "item_key": "b-only",
         "value": {"text": "项目B专属决定"}}])
    push_report_script(fake)

    async def _():
        r = await apost(c, pb["id"])
        rec = await wait_run(c, r.json()["id"])
        assert rec["status"] == "succeeded"
        md = Path(rec["result_path"]).read_text(encoding="utf-8")
        assert "项目B专属决定" in md or "b-notes.md" in md
        assert "progress.md" not in md
        assert "导出格式为 CSV" not in md
        note_refs = [e["ref"] for e in rec["source_refs"] if e["type"] == "note"]
        assert all(ref.startswith(("b-notes.md", "notes/b-notes.md", "README.md"))
                   for ref in note_refs)
        await c.aclose()
    run(_())


# ---------- SSE 进度（真实回环服务器；ASGITransport 不支持 SSE 断连检测） ----------

def _start_live_server(app):
    import threading
    import time

    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=0,
                            log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(500):
        if server.started:
            break
        time.sleep(0.02)
    assert server.started, "uvicorn 启动失败"
    port = server.servers[0].sockets[0].getsockname()[1]
    return server, thread, f"http://127.0.0.1:{port}"


def test_preview_report_sources_is_read_only(env):
    from datetime import date, timedelta

    c, project, root = setup(env)
    today = date.today()
    (root / "最近笔记.md").write_text("本地测试记录", encoding="utf8")
    pid = project["id"]
    run(c.post(f"/api/projects/{pid}/memories", json={
        "kind": "task", "value": {"title": "完成测试", "status": "done", "completed_on": today.isoformat()},
    }))
    url = f"/api/projects/{pid}/reports/preview"
    result = run(c.get(url, params={"start_date": today.isoformat(),
                                    "end_date": (today + timedelta(days=1)).isoformat()}))
    assert result.status_code == 200, result.json()
    counts = result.json()
    assert counts["completed_in_range"] == 1 and counts["notes"] >= 1
    assert "本地测试记录" not in result.text
    assert not run(c.get(f"/api/projects/{pid}/reports")).json()["runs"]
    run(c.aclose())


def test_sse_progress_events(env):
    import threading

    app, fake, tmp = env
    c0, p, root = setup(env)
    run(c0.aclose())
    gate = threading.Event()

    async def gated_plan(payload):
        while not gate.is_set():
            await asyncio.sleep(0.01)
        return PLAN1
    fake.push(gated_plan)
    fake.push(plan2)
    fake.push(draft_fn)
    server, thread, base = _start_live_server(app)

    async def _():
        async with httpx.AsyncClient(base_url=base, timeout=30) as c:
            r = await apost(c, p["id"])
            run_id = r.json()["id"]
            events = []
            async with c.stream("GET", f"/api/runs/{run_id}/events") as resp:
                name = None
                async for line in resp.aiter_lines():
                    if line.startswith("event:"):
                        name = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        events.append((name, data))
                        if name == "snapshot":
                            gate.set()
                        if name == "done":
                            break
            names = [n for n, _ in events]
            assert names[0] == "snapshot"
            assert "done" in names
            step_events = [d for n, d in events if n == "step"]
            assert any(s["step"] == "gather_evidence" and s["status"] == "succeeded"
                       for s in step_events)
            assert any(s["step"] == "export" and s["status"] == "succeeded"
                       for s in step_events)
            done = next(d for n, d in events if n == "done")
            assert done["run"]["status"] == "succeeded"
            # 已完成的运行：SSE 立即给出快照并结束
            async with c.stream("GET", f"/api/runs/{run_id}/events") as resp2:
                lines = [ln async for ln in resp2.aiter_lines()]
            assert any(ln.startswith("event: snapshot") for ln in lines)
    try:
        run(_())
    finally:
        gate.set()
        server.should_exit = True
        thread.join(timeout=10)
