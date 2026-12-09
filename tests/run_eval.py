"""阶段四评测：约 20 组样例，覆盖跨会话纠错、历史追溯、同名任务、跨项目隔离和周报引用。

运行：G:\\anaconda3\\python.exe tests/run_eval.py
输出：docs/评测结果.md（状态更新正确率、歧义追问情况、引用正确率、生成耗时）。

说明：评测使用可替换测试客户端（脚本化模型输出），度量编排与校验链路的正确性；
真实模型联调需配置 PERSONAL_AGENT_* 环境变量后按 README 验证。
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from backend import memory_service as ms  # noqa: E402
from backend.errors import ServiceError  # noqa: E402
from backend.main import create_app  # noqa: E402
from fakes import FakeModelClient  # noqa: E402
from sample_project import make_sample_project  # noqa: E402
from test_reports import PLAN1, plan2, draft_fn, push_report_script, START, END  # noqa: E402


def rid():
    return str(uuid.uuid4())


def ck(rec, label, cond):
    rec["checks"].append((label, bool(cond)))


class Harness:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.fake = FakeModelClient()
        self.app = create_app(data_dir=tmp / "data", model_client=self.fake)
        self.app.state.store.data["extraction_mode"] = "sync_fallback"
        self.app.state.store.data["streaming"] = "off"
        self.conn = self.app.state.conn
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://eval")

    async def ev(self, tid):
        d = (await self.client.get(f"/api/threads/{tid}/messages")).json()
        return d["events"][-1] if d["events"] else None

    async def turn(self, tid):
        d = (await self.client.get(f"/api/threads/{tid}/messages")).json()
        return d["turns"][-1] if d["turns"] else None

    async def aclose(self):
        await self.client.aclose()
        self.conn.close()

    async def new_project(self, name="示例项目", root=None):
        root = root or make_sample_project(self.tmp / f"proj-{name}")
        r = await self.client.post("/api/projects",
                                   json={"name": name, "root_path": str(root)})
        return r.json(), root

    async def new_thread(self, pid):
        return (await self.client.post(f"/api/projects/{pid}/threads")).json()

    async def send(self, tid, content, output, reply_to=None, request_id=None):
        self.fake.push(output)
        r = await self.client.post(f"/api/threads/{tid}/messages", json={
            "request_id": request_id or rid(), "content": content,
            "reply_to_event_id": reply_to})
        return r

    async def memories(self, pid):
        return (await self.client.get(f"/api/projects/{pid}/memories")).json()

    async def report(self, pid, request_id=None, start=START, end=END):
        t0 = time.monotonic()
        r = await self.client.post(f"/api/projects/{pid}/reports", json={
            "request_id": request_id or rid(), "start_date": start, "end_date": end})
        run_id = r.json()["id"]
        for _ in range(750):
            rec = (await self.client.get(f"/api/runs/{run_id}")).json()
            if rec["status"] in ("succeeded", "failed"):
                return rec, time.monotonic() - t0
            await asyncio.sleep(0.02)
        raise AssertionError("报告运行超时")


def task_out(key, title, status="todo", evidence=None, **extra):
    value = {"title": title, "status": status, **extra}
    return {"kind": "task", "item_key": key, "value": value,
            "evidence": evidence or title}


def find(mem, kind, key=None):
    return next((i for i in mem["items"]
                 if i["kind"] == kind and (key is None or i["item_key"] == key)), None)


# ---------- 用例 ----------

async def e01(h, rec):
    p, _ = await h.new_project()
    ta, tb = await h.new_thread(p["id"]), await h.new_thread(p["id"])
    await h.send(ta["id"], "先做登录", {"updates": [
        task_out("login", "登录", "doing", "先做登录"),
        {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"}]})
    await h.send(tb["id"], "接下来先做 CSV 导出", {"updates": [
        task_out("csv", "CSV 导出", "todo", "CSV 导出"),
        {"kind": "focus", "value": {"task_key": "csv"}, "evidence": "CSV 导出"}]})
    mem = await h.memories(p["id"])
    focus = find(mem, "focus")
    csv = find(mem, "task", "csv")
    ck(rec, "会话B更正后优先事项为CSV导出", focus["value"]["task_id"] == csv["id"])
    vers = (await h.client.get(f"/api/memories/{focus['id']}/versions")).json()["versions"]
    ck(rec, "历史保留两个版本", len(vers) == 2)


async def e02(h, rec):
    p, _ = await h.new_project()
    ta, tb = await h.new_thread(p["id"]), await h.new_thread(p["id"])
    await h.send(ta["id"], "导出格式确定为 CSV", {"updates": [
        {"kind": "decision", "item_key": "fmt", "value": {"text": "导出格式为 CSV"},
         "evidence": "导出格式确定为 CSV"}]})
    await h.send(tb["id"], "更正：导出格式改为 PDF，因为需要排版", {"updates": [
        {"kind": "decision", "item_key": "fmt",
         "value": {"text": "导出格式为 PDF", "reason": "需要排版"},
         "evidence": "导出格式改为 PDF"}]})
    mem = await h.memories(p["id"])
    d = find(mem, "decision", "fmt")
    ck(rec, "决定更正为PDF", d["value"]["text"] == "导出格式为 PDF")
    ck(rec, "理由保留", d["value"]["reason"] == "需要排版")
    ck(rec, "来源定位到会话B", d["source"]["message"]["thread_id"] == tb["id"])


async def e03(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录", {"updates": [
        task_out("login", "登录", "doing", "先做登录")]})
    h.conn.close()
    app2 = create_app(data_dir=h.tmp / "data", model_client=h.fake)
    app2.state.store.data["extraction_mode"] = "sync_fallback"
    app2.state.store.data["streaming"] = "off"
    c2 = httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://eval2")
    mem = (await c2.get(f"/api/projects/{p['id']}/memories")).json()
    ck(rec, "重启后读到最新任务", find(mem, "task", "login")["value"]["status"] == "doing")
    t2 = (await c2.post(f"/api/projects/{p['id']}/threads")).json()
    h.fake.push({"updates": []})
    r = await c2.post(f"/api/threads/{t2['id']}/messages",
                      json={"request_id": rid(), "content": "现在做到哪了"})
    d = (await c2.get(f"/api/threads/{t2['id']}/messages")).json()
    ck(rec, "新会话可回答当前状态", d["turns"][-1]["status"] == "judged")
    await c2.aclose()
    app2.state.conn.close()


async def e04(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录", {"updates": [
        {"kind": "decision", "item_key": "order", "value": {"text": "先做登录"},
         "evidence": "先做登录"}]})
    await asyncio.sleep(0.005)
    t1 = ms.now_ms()
    await asyncio.sleep(0.005)
    await h.send(t["id"], "改为先做导出", {"updates": [
        {"kind": "decision", "item_key": "order", "value": {"text": "先做导出"},
         "evidence": "先做导出"}]})
    old = (await h.client.get(f"/api/projects/{p['id']}/memories?at={t1}")).json()
    ck(rec, "历史时点返回旧决定", find(old, "decision", "order")["value"]["text"] == "先做登录")
    now = await h.memories(p["id"])
    ck(rec, "当前返回新决定", find(now, "decision", "order")["value"]["text"] == "先做导出")


async def e05(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录，因为依赖最少", {"updates": [
        {"kind": "decision", "item_key": "order",
         "value": {"text": "先做登录", "reason": "依赖最少"}, "evidence": "先做登录"}]})
    mem = await h.memories(p["id"])
    d = find(mem, "decision", "order")
    mid = d["source"]["message"]["id"]
    src = (await h.client.get(f"/api/messages/{mid}")).json()
    ck(rec, "来源消息可定位原文", "依赖最少" in src["message"]["content"])
    ck(rec, "原因有记录时展示原因", d["value"]["reason"] == "依赖最少")


async def e06(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录", {"updates": [
        task_out("login", "登录", "doing", "先做登录"),
        {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"}]})
    mem = await h.memories(p["id"])
    login = find(mem, "task", "login")
    res = await h.send(t["id"], "登录完成了", {"updates": [
        {"kind": "task", "item_id": login["id"], "value": {"status": "done"},
         "evidence": "登录完成了"}]})
    ck(rec, "登录变为完成", (await h.ev(t["id"]))["status"] == "applied")
    mem2 = await h.memories(p["id"])
    ck(rec, "优先事项同次清空", find(mem2, "focus")["value"]["task_id"] is None)


async def e07(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录", {"updates": [
        task_out("login", "登录", "doing", "先做登录"),
        {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"}]})
    mem = await h.memories(p["id"])
    login = find(mem, "task", "login")
    await h.send(t["id"], "登录完成了，接下来先做 CSV 导出", {"updates": [
        {"kind": "task", "item_id": login["id"], "value": {"status": "done"},
         "evidence": "登录完成了"},
        task_out("csv", "CSV 导出", "todo", "CSV 导出"),
        {"kind": "focus", "value": {"task_key": "csv"}, "evidence": "CSV 导出"}]})
    mem2 = await h.memories(p["id"])
    csv = find(mem2, "task", "csv")
    ck(rec, "切换到用户明确指定的新任务", find(mem2, "focus")["value"]["task_id"] == csv["id"])


async def e08(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    r = await h.send(t["id"], "我可能会加个 Excel 导出", {"updates": []})
    ck(rec, "临时设想不写入记忆", (await h.turn(t["id"]))["status"] == "judged")
    mem = await h.memories(p["id"])
    ck(rec, "记忆视图无新增", mem["items"] == [])


async def e09(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "所有项目的周报以后按完成、阻塞、下一步写",
                 {"updates": [
                     {"kind": "report_preference", "scope": "personal",
                      "value": {"sections": ["已完成", "阻塞", "下一步"]},
                      "evidence": "所有项目的周报"}]})
    mem = await h.memories(p["id"])
    ck(rec, "个人默认偏好生效", mem["effective_report_preference"]["project_id"] is None)
    await h.send(t["id"], "这个项目周报加一栏风险", {"updates": [
        {"kind": "report_preference",
         "value": {"sections": ["已完成", "阻塞", "下一步", "风险"]},
         "evidence": "这个项目周报"}]})
    mem2 = await h.memories(p["id"])
    ck(rec, "项目设置覆盖个人默认",
       mem2["effective_report_preference"]["value"]["sections"][-1] == "风险")


async def e10(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "先做登录，之后做 CSV 导出和 PDF 导出",
                 {"updates": [
                     task_out("login", "登录", "doing", "先做登录"),
                     task_out("csv", "CSV 导出", "todo", "CSV 导出"),
                     task_out("pdf", "PDF 导出", "todo", "PDF 导出"),
                     {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"}]})
    mem = await h.memories(p["id"])
    login, csv, pdf = (find(mem, "task", k) for k in ("login", "csv", "pdf"))

    def ambiguous(payload):
        return {"updates": [{"kind": "task", "item_id": login["id"],
                             "value": {"status": "done"}, "evidence": "登录完成了"}],
                "clarifications": [{"question": "接下来做 CSV 导出，还是 PDF 导出？",
                                    "options": [{"item_id": csv["id"], "label": "CSV 导出"},
                                                {"item_id": pdf["id"], "label": "PDF 导出"}],
                                    "kind": "focus_target"}]}
    r = await h.send(t["id"], "登录完成了，接下来做导出", ambiguous)
    ev = await h.ev(t["id"])
    res = ev["result"]
    ck(rec, "明确项先保存", ev["status"] == "needs_clarification"
       and any(a["kind"] == "task" for a in res["applied"]))
    ck(rec, "追问给出两个已知选项", len(res["clarification"]["options"]) == 2)
    rec["clarification"] = True
    rec["_ids"] = (ev["id"], csv["id"], pdf["id"], t["id"])


async def e11(h, rec):
    await e10(h, rec)
    orig_id, csv_id, pdf_id, tid = rec["_ids"]
    r = await h.send(tid, "CSV 导出", {"updates": [
        {"kind": "focus", "value": {"task_id": csv_id}, "evidence": "CSV 导出"}]},
        reply_to=orig_id)
    res = (await h.ev(tid))["result"]
    ck(rec, "补答生效", res["status"] == "applied")
    ck(rec, "原问题标记resolved", res.get("resolved_event_id") == orig_id)
    mem = await h.memories((await h.client.get("/api/projects")).json()["projects"][0]["id"])
    focus = find(mem, "focus")
    ck(rec, "来源可回看原问题", focus["source"]["original_question"] is not None)
    ck(rec, "优先事项为CSV导出", focus["value"]["task_id"] == csv_id)


async def e12(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "建任务A和任务B", {"updates": [
        task_out("a", "任务A", "todo", "任务A"), task_out("b", "任务B", "todo", "任务B")]})
    mem = await h.memories(p["id"])
    ia, ib = find(mem, "task", "a"), find(mem, "task", "b")
    r = await h.send(t["id"], "接下来做一个任务", {"updates": [],
        "clarifications": [{"question": "接下来做任务A还是任务B？",
                           "options": [{"item_id": ia["id"], "label": "任务A"},
                                       {"item_id": ib["id"], "label": "任务B"}],
                           "kind": "focus_target"}]})
    orig = r.json()["event"]["id"]
    await h.send(t["id"], "取消任务A", {"updates": [
        {"kind": "task", "item_id": ia["id"], "value": {"status": "cancelled"},
         "evidence": "取消任务A"}]})
    r2 = await h.send(t["id"], "任务A", {"updates": [
        {"kind": "focus", "value": {"task_id": ia["id"]}, "evidence": "任务A"}]},
        reply_to=orig)
    res = (await h.ev(t["id"]))["result"]
    ck(rec, "目标已变化时提供最新情况", res["status"] == "needs_clarification"
       and "已取消" in res["clarification"]["question"])
    ck(rec, "选项剔除不可用任务", all(o["item_id"] != ia["id"]
                                   for o in res["clarification"]["options"]))
    rec["clarification"] = True


async def e13(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    request_id = rid()
    out = {"updates": [task_out("x", "任务X", "todo", "任务X")]}
    r1 = await h.send(t["id"], "建任务X", out, request_id=request_id)
    r2 = await h.send(t["id"], "建任务X", out, request_id=request_id)
    ck(rec, "重放复用回执", r2.json()["replayed"] is True
       and r2.json()["result"]["status"] == r1.json()["result"]["status"])
    mem = await h.memories(p["id"])
    vers = (await h.client.get(f"/api/memories/{find(mem,'task','x')['id']}/versions")).json()
    ck(rec, "重放不新增版本", len(vers["versions"]) == 1)


async def e14(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "建决定", {"updates": [
        {"kind": "decision", "item_key": "d", "value": {"text": "旧决定"}, "evidence": "建决定"}]})
    mem = await h.memories(p["id"])
    item = find(mem, "decision", "d")
    request_id = rid()
    body = {"request_id": request_id, "expected_version": item["version"],
            "value": {"text": "新决定"}}
    r1 = await h.client.patch(f"/api/memories/{item['id']}", json=body)
    r2 = await h.client.patch(f"/api/memories/{item['id']}", json=body)
    ck(rec, "面板重复提交同一结果", r2.json()["replayed"] is True
       and r2.json()["result"] == r1.json()["result"])


async def e15(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "建决定", {"updates": [
        {"kind": "decision", "item_key": "d", "value": {"text": "v1"}, "evidence": "建决定"}]})
    mem = await h.memories(p["id"])
    item = find(mem, "decision", "d")
    await h.client.patch(f"/api/memories/{item['id']}", json={
        "request_id": rid(), "expected_version": 1, "value": {"text": "v2"}})
    stale = await h.client.patch(f"/api/memories/{item['id']}", json={
        "request_id": rid(), "expected_version": 1, "value": {"text": "过期"}})
    res = stale.json()["result"]
    ck(rec, "旧版本提交提示已更新", res["status"] == "conflict"
       and res["conflict"]["current_value"]["text"] == "v2")
    vers = (await h.client.get(f"/api/memories/{item['id']}/versions")).json()["versions"]
    ck(rec, "历史只有实际生效版本", [v["value"]["text"] for v in vers] == ["v2", "v1"])


async def e16(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "建决定", {"updates": [
        {"kind": "decision", "item_key": "d", "value": {"text": "旧"}, "evidence": "建决定"}]})
    mem = await h.memories(p["id"])
    item = find(mem, "decision", "d")
    await h.client.patch(f"/api/memories/{item['id']}", json={
        "request_id": rid(), "expected_version": item["version"], "archive": True})
    mem2 = await h.memories(p["id"])
    ck(rec, "归档离开当前视图", find(mem2, "decision", "d") is None)
    vers = (await h.client.get(f"/api/memories/{item['id']}/versions")).json()["versions"]
    ck(rec, "归档版本可回查且来源为面板", vers[0]["is_archived"]
       and vers[0]["source"]["source"] == "panel")


async def e17(h, rec):
    pa, _ = await h.new_project("项目A")
    pb, _ = await h.new_project("项目B")
    ta, tb = await h.new_thread(pa["id"]), await h.new_thread(pb["id"])
    await h.send(ta["id"], "登录完成了", {"updates": [
        task_out("login", "登录", "done", "登录完成了")]})
    await h.send(tb["id"], "登录还在做", {"updates": [
        task_out("login", "登录", "doing", "登录还在做")]})
    ma, mb = await h.memories(pa["id"]), await h.memories(pb["id"])
    ck(rec, "同名任务互不影响", find(ma, "task", "login")["value"]["status"] == "done"
       and find(mb, "task", "login")["value"]["status"] == "doing")
    ck(rec, "条目身份独立", find(ma, "task", "login")["id"] != find(mb, "task", "login")["id"])


async def e18(h, rec):
    pa, ra = await h.new_project("项目A")
    root_b = make_sample_project(h.tmp / "proj-B", note_name="b-notes.md")
    r = await h.client.post("/api/projects", json={"name": "项目B", "root_path": str(root_b)})
    pb = r.json()
    push_report_script(h.fake)
    run_rec, secs = await h.report(pb["id"])
    rec["report_seconds"] = secs
    ck(rec, "报告成功", run_rec["status"] == "succeeded")
    md = Path(run_rec["result_path"]).read_text(encoding="utf-8")
    note_refs = [e["ref"].split("#")[0] for e in run_rec["source_refs"]
                 if e["type"] == "note"]
    ck(rec, "取证限于当前项目", "progress.md" not in md and note_refs
       and all(r in ("notes/b-notes.md", "README.md") for r in note_refs))


async def e19(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    await h.send(t["id"], "登录完成了，导出格式确定为 CSV", {"updates": [
        task_out("login", "登录", "done", "登录完成了", completed_on="2026-12-02"),
        {"kind": "decision", "item_key": "fmt",
         "value": {"text": "导出格式为 CSV", "reason": "表格分析"}, "evidence": "导出格式确定为 CSV"}]})
    push_report_script(h.fake)
    run_rec, secs = await h.report(p["id"])
    rec["report_seconds"] = secs
    ck(rec, "报告成功", run_rec["status"] == "succeeded")
    md = Path(run_rec["result_path"]).read_text(encoding="utf-8")
    pool_ids = {e["id"] for e in run_rec["source_refs"]}
    cited = re.findall(r"来源：([^）]+)", md)
    ids = [s.strip() for grp in cited for s in grp.split(",")]
    valid = sum(1 for i in ids if i in pool_ids)
    rec["citations"] = [valid, len(ids)]
    ck(rec, "日期范围与栏目齐全", "2026-12-01" in md and "## 已完成" in md
       and "## 阻塞" in md and "## 下一步" in md)
    ck(rec, "文件可打开", Path(run_rec["result_path"]).is_file())
    ck(rec, "完成日期按实际日期归入", "2026-12-02" in md)


async def e20(h, rec):
    root = make_sample_project(h.tmp / "proj-nogit", with_git=False)
    r = await h.client.post("/api/projects", json={"name": "无Git", "root_path": str(root)})
    p = r.json()
    push_report_script(h.fake)
    run_rec, secs = await h.report(p["id"])
    rec["report_seconds"] = secs
    md = Path(run_rec["result_path"]).read_text(encoding="utf-8")
    ck(rec, "无Git仓库标明缺口并继续生成", run_rec["status"] == "succeeded"
       and "没有 Git 仓库" in md)


async def e21(h, rec):
    root = make_sample_project(h.tmp / "proj-empty", note_day="2026-11-02",
                               commit_days=("2026-11-01",))
    r = await h.client.post("/api/projects", json={"name": "空范围", "root_path": str(root)})
    p = r.json()
    push_report_script(h.fake)
    run_rec, secs = await h.report(p["id"])
    rec["report_seconds"] = secs
    md = Path(run_rec["result_path"]).read_text(encoding="utf-8")
    ck(rec, "空时段占位与缺口说明", "该时段暂无可核对事项" in md and "## 资料缺口" in md)


async def e22(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    request_id = rid()
    out = {"updates": [task_out("x", "任务X", "todo", "任务X")]}
    for code, msg in (("auth_error", "模型服务拒绝了认证或访问请求"),
                      ("rate_limited", "模型服务暂时无法完成请求"),
                      ("timeout", "模型服务响应超时")):
        r = await h.send(t["id"], "建任务X", ServiceError(code, msg, 502),
                         request_id=request_id)
        ck(rec, f"{code}：事件保留pending无写入",
           r.json()["event"]["status"] == "pending"
           and r.json()["result"]["last_error"]["code"] == code)
    mem = await h.memories(p["id"])
    ck(rec, "故障期间本地记忆可浏览", mem["items"] == [])
    r = await h.send(t["id"], "建任务X", out, request_id=request_id)
    ck(rec, "恢复后重试原请求成功", r.json()["event"]["status"] == "applied")


async def e23(h, rec):
    p, _ = await h.new_project()
    t = await h.new_thread(p["id"])
    r = await h.send(t["id"], "记录决定", {"unexpected": "shape"})
    ck(rec, "无效结构化输出拒绝写入", (await h.turn(t["id"]))["status"] == "failed")
    mem = await h.memories(p["id"])
    ck(rec, "无成功写入回执", mem["items"] == [])


CASES = [
    ("E01", "跨会话更正优先事项", "跨会话纠错", e01),
    ("E02", "跨会话更正决定并保留理由", "跨会话纠错", e02),
    ("E03", "重启后新会话读取最新状态", "跨会话纠错", e03),
    ("E04", "按历史时点查询旧值", "历史追溯", e04),
    ("E05", "来源消息与原话定位", "历史追溯", e05),
    ("E06", "完成任务自动清空优先事项", "自动记忆", e06),
    ("E07", "完成并切换到明确新任务", "自动记忆", e07),
    ("E08", "临时设想不写入记忆", "自动记忆", e08),
    ("E09", "个人偏好默认与项目覆盖", "自动记忆", e09),
    ("E10", "同名候选歧义追问", "歧义追问", e10),
    ("E11", "补答关联原问题并resolved", "歧义追问", e11),
    ("E12", "补答时目标已变化刷新追问", "歧义追问", e12),
    ("E13", "聊天重复提交重放", "重放与冲突", e13),
    ("E14", "面板编辑重复提交重放", "重放与冲突", e14),
    ("E15", "面板旧版本提交冲突", "重放与冲突", e15),
    ("E16", "归档可追踪可回查", "重放与冲突", e16),
    ("E17", "跨项目同名任务隔离", "项目隔离", e17),
    ("E18", "跨项目报告取证隔离", "项目隔离", e18),
    ("E19", "周报引用正确率与文件可打开", "周报引用", e19),
    ("E20", "无Git仓库缺口标注", "周报引用", e20),
    ("E21", "空时段占位与缺口", "周报引用", e21),
    ("E22", "模型断连/认证/限流与重试", "故障提示", e22),
    ("E23", "无效结构化输出拒绝", "故障提示", e23),
]


async def main():
    results = []
    for cid, name, cat, fn in CASES:
        tmp = Path(tempfile.mkdtemp(prefix="continuum-eval-"))
        h = Harness(tmp)
        rec = {"id": cid, "name": name, "category": cat, "checks": [],
               "citations": [0, 0], "report_seconds": None,
               "clarification": None, "error": None}
        try:
            await fn(h, rec)
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
        await h.aclose()
        results.append(rec)
        passed = all(ok for _, ok in rec["checks"]) and not rec["error"]
        print(f"{cid} {'PASS' if passed else 'FAIL'} {name}"
              + (f"  [{rec['error']}]" if rec["error"] else ""))

    total_checks = sum(len(r["checks"]) for r in results)
    ok_checks = sum(1 for r in results for _, ok in r["checks"] if ok)
    cases_passed = sum(1 for r in results
                       if not r["error"] and all(ok for _, ok in r["checks"]))
    clar = [r for r in results if r["clarification"] is not None]
    clar_ok = sum(1 for r in clar if not r["error"] and all(ok for _, ok in r["checks"]))
    cit_valid = sum(r["citations"][0] for r in results)
    cit_total = sum(r["citations"][1] for r in results)
    times = [r["report_seconds"] for r in results if r["report_seconds"] is not None]

    lines = ["# Continuum 第一版评测结果", "",
             f"- 运行时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}（本地时区）",
             f"- 运行环境：Windows · Python {sys.version.split()[0]} · 可替换测试客户端（脚本化模型输出）",
             "- 说明：评测度量编排、校验与持久化链路的正确性；真实模型联调需配置 "
             "`PERSONAL_AGENT_BASE_URL / API_KEY / MODEL` 后按 README 验证。", "",
             "## 汇总", "",
             f"| 指标 | 结果 |", "| --- | --- |",
             f"| 用例通过 | {cases_passed}/{len(results)} |",
             f"| 状态更新正确率（断言通过） | {ok_checks}/{total_checks} = "
             f"{ok_checks / total_checks:.1%} |",
             f"| 歧义追问正确率 | {clar_ok}/{len(clar)} |",
             f"| 引用正确率 | {cit_valid}/{cit_total} = "
             f"{(cit_valid / cit_total if cit_total else 1):.1%} |",
             f"| 周报生成耗时 | " +
             ("、".join(f"{t:.2f}s" for t in times) if times else "无") + " |", "",
             "## 明细", "",
             "| 编号 | 类别 | 样例 | 结果 | 断言 | 引用 | 耗时 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in results:
        passed = not r["error"] and all(ok for _, ok in r["checks"])
        checks = f"{sum(1 for _, ok in r['checks'] if ok)}/{len(r['checks'])}"
        cit = (f"{r['citations'][0]}/{r['citations'][1]}"
               if r["citations"][1] else "—")
        secs = f"{r['report_seconds']:.2f}s" if r["report_seconds"] else "—"
        lines.append(f"| {r['id']} | {r['category']} | {r['name']} | "
                     f"{'通过' if passed else '失败'} | {checks} | {cit} | {secs} |")
    lines += ["", "## 断言明细", ""]
    for r in results:
        lines.append(f"### {r['id']} {r['name']}")
        if r["error"]:
            lines.append(f"- 运行异常：`{r['error']}`")
        for label, ok in r["checks"]:
            lines.append(f"- [{'x' if ok else ' '}] {label}")
        lines.append("")
    lines += ["## 验收对照", "",
              "| 验收 | 覆盖样例 |", "| --- | --- |",
              "| AC-01 跨会话与重启 | E01、E02、E03、E04、E05 |",
              "| AC-02 歧义与补答 | E10、E11、E12 |",
              "| AC-03 重放与版本冲突 | E13、E14、E15、E16 |",
              "| AC-04 周报与引用 | E18、E19、E20、E21 |",
              "| AC-05 模型故障提示 | E22、E23 |",
              "| AC-06 项目隔离 | E17、E18 |", ""]
    out = ROOT / "docs" / "评测结果.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n汇总：用例 {cases_passed}/{len(results)}，断言 {ok_checks}/{total_checks}，"
          f"引用 {cit_valid}/{cit_total}；结果已写入 {out}")
    return 0 if cases_passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
