"""阶段二验收：自动记忆、澄清补答、故障注入（AC-01 / AC-02 / AC-05）。

使用可替换假客户端走完整 API 流程。
"""
from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest

from backend.errors import ServiceError
from backend.main import create_app
from fakes import FakeModelClient


def rid():
    return str(uuid.uuid4())


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def env(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    fake = FakeModelClient()
    app = create_app(data_dir=tmp_path / "data", model_client=fake)

    async def flow():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            p = (await c.post("/api/projects", json={"name": "示例", "root_path": str(root)})).json()
            return c, p
    return app, fake, root


def setup_project(env):
    app, fake, root = env

    async def _():
        transport = httpx.ASGITransport(app=app)
        c = httpx.AsyncClient(transport=transport, base_url="http://test")
        p = (await c.post("/api/projects", json={"name": "示例", "root_path": str(root)})).json()
        t = (await c.post(f"/api/projects/{p['id']}/threads")).json()
        return c, p, t
    return run(_())


def send(c, tid, content, request_id=None, reply_to=None):
    async def _():
        r = await c.post(f"/api/threads/{tid}/messages", json={
            "request_id": request_id or rid(), "content": content,
            "reply_to_event_id": reply_to})
        return r
    return run(_())


def memories(c, pid):
    return run(c.get(f"/api/projects/{pid}/memories")).json()


def test_ac02_clarification_and_reply(env):
    app, fake, root = env
    c, p, ta = setup_project(env)
    pid = p["id"]

    # 会话A：建立登录 + 两个导出候选
    fake.push({"reply_text": "已记录任务，当前优先登录。", "updates": [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"},
         "evidence": "先做登录"},
        {"kind": "task", "item_key": "csv-export", "value": {"title": "CSV 导出"},
         "evidence": "CSV 导出"},
        {"kind": "task", "item_key": "pdf-export", "value": {"title": "PDF 导出"},
         "evidence": "PDF 导出"},
        {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"},
    ]})
    r1 = send(c, ta["id"], "先做登录，之后做 CSV 导出和 PDF 导出")
    assert r1.status_code == 200
    assert r1.json()["result"]["status"] == "applied"
    mem = memories(c, pid)
    focus = next(i for i in mem["items"] if i["kind"] == "focus")
    login = next(i for i in mem["items"] if i["item_key"] == "login")
    assert focus["value"]["task_id"] == login["id"]

    # 会话B：登录完成 + 歧义的“导出”
    tb = run(c.post(f"/api/projects/{pid}/threads")).json()

    def ambiguous(payload):
        tasks = {m["item_key"]: m for m in payload["current_memories"] if m["kind"] == "task"}
        return {"reply_text": "已更新登录为完成。接下来做 CSV 导出，还是 PDF 导出？",
                "updates": [{"kind": "task", "item_id": tasks["login"]["id"],
                             "value": {"status": "done"}, "evidence": "登录完成了"}],
                "clarification": {"question": "接下来做 CSV 导出，还是 PDF 导出？",
                                  "options": [
                                      {"item_id": tasks["csv-export"]["id"], "label": "CSV 导出"},
                                      {"item_id": tasks["pdf-export"]["id"], "label": "PDF 导出"}],
                                  "kind": "focus_target"}}
    fake.push(ambiguous)
    r2 = send(c, tb["id"], "登录完成了，接下来做导出")
    res2 = r2.json()["result"]
    assert res2["status"] == "needs_clarification"
    assert any(a["kind"] == "task" and a["value"]["status"] == "done" for a in res2["applied"])
    assert any(a.get("auto_cleared") for a in res2["applied"])
    assert res2["clarification"]["question"] == "接下来做 CSV 导出，还是 PDF 导出？"
    orig_event_id = r2.json()["event"]["id"]
    mem2 = memories(c, pid)
    assert next(i for i in mem2["items"] if i["kind"] == "focus")["value"]["task_id"] is None

    # 补答：选择 CSV 导出
    def reply_fn(payload):
        tasks = {m["item_key"]: m for m in payload["current_memories"] if m["kind"] == "task"}
        return {"reply_text": "已将 CSV 导出设为当前优先事项。",
                "updates": [{"kind": "focus", "value": {"task_id": tasks["csv-export"]["id"]},
                             "evidence": "CSV 导出"}]}
    fake.push(reply_fn)
    reply_rid = rid()
    r3 = send(c, tb["id"], "CSV 导出", request_id=reply_rid, reply_to=orig_event_id)
    res3 = r3.json()["result"]
    assert res3["status"] == "applied"
    assert res3["resolved_event_id"] == orig_event_id
    csv = next(i for i in memories(c, pid)["items"] if i["item_key"] == "csv-export")
    focus3 = next(i for i in memories(c, pid)["items"] if i["kind"] == "focus")
    assert focus3["value"]["task_id"] == csv["id"]
    # 来源可定位补答与原问题
    assert focus3["source"]["reply_to_event_id"] == orig_event_id
    assert focus3["source"]["original_question"]["question"] == "接下来做 CSV 导出，还是 PDF 导出？"
    assert focus3["source"]["message"]["content"] == "CSV 导出"

    # 新会话C读到最新优先事项（AC-01）
    tc = run(c.post(f"/api/projects/{pid}/threads")).json()
    memc = memories(c, pid)
    assert next(i for i in memc["items"] if i["kind"] == "focus")["value"]["task_id"] == csv["id"]

    # 补答重放：同一结果，不新增版本
    r3b = send(c, tb["id"], "CSV 导出", request_id=reply_rid, reply_to=orig_event_id)
    assert r3b.json()["replayed"] is True
    assert r3b.json()["result"]["status"] == "applied"
    versions = run(c.get(f"/api/memories/{focus3['id']}/versions")).json()["versions"]
    assert len(versions) == 3  # login优先 → 清空 → CSV优先

    # 原事件已 resolved，重开应用后事件列表可见
    events = run(c.get(f"/api/threads/{tb['id']}/messages")).json()["events"]
    orig = next(e for e in events if e["id"] == orig_event_id)
    assert orig["status"] == "resolved"
    run(c.aclose())


def test_ac05_model_failures_keep_pending_and_retry(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    request_id = rid()

    # 认证失败：无写入，事件 pending，显示错误
    fake.push(ServiceError("auth_error", "模型服务拒绝了认证或访问请求", 502))
    r = send(c, t["id"], "登录完成了", request_id=request_id)
    body = r.json()
    assert body["event"]["status"] == "pending"
    assert body["result"]["last_error"]["code"] == "auth_error"
    assert memories(c, p["id"])["items"] == []

    # 限流：同样保留 pending
    fake.push(ServiceError("rate_limited", "模型服务暂时无法完成请求", 503, retryable=True))
    r2 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert r2.json()["result"]["last_error"]["code"] == "rate_limited"

    # 恢复后沿用同一请求标识重试成功
    fake.push({"reply_text": "已更新登录为完成。", "updates": [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "done"},
         "evidence": "登录完成了"}]})
    r3 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert r3.json()["event"]["status"] == "applied"
    items = memories(c, p["id"])["items"]
    assert items[0]["value"]["status"] == "done"

    # 已处理请求重放：复用回执
    r4 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert r4.json()["replayed"] is True
    assert r4.json()["result"]["status"] == "applied"

    # 同一请求标识不同输入：冲突
    r5 = send(c, t["id"], "别的内容", request_id=request_id)
    assert r5.status_code == 409
    assert r5.json()["error"]["code"] == "request_conflict"
    run(c.aclose())


def test_invalid_structured_output_rejected(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    fake.push({"unexpected": "shape"})
    r = send(c, t["id"], "记录一个决定")
    assert r.json()["result"]["last_error"]["code"] == "invalid_output"
    assert r.json()["event"]["status"] == "pending"
    assert memories(c, p["id"])["items"] == []
    run(c.aclose())


def test_evidence_must_quote_user(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    fake.push({"reply_text": "x", "updates": [
        {"kind": "task", "item_key": "x", "value": {"title": "X"},
         "evidence": "用户没说过的话"}]})
    r = send(c, t["id"], "今天天气不错")
    assert r.json()["result"]["last_error"]["code"] == "invalid_output"
    assert memories(c, p["id"])["items"] == []
    run(c.aclose())


def test_candidate_scope_enforced(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    fake.push({"reply_text": "x", "updates": [
        {"kind": "task", "item_id": 99999, "value": {"status": "done"}, "evidence": "完成"}]})
    r = send(c, t["id"], "完成任务")
    assert r.json()["result"]["last_error"]["code"] == "invalid_output"
    run(c.aclose())


def test_personal_preference_via_chat(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    fake.push({"reply_text": "已保存个人默认周报偏好。", "updates": [
        {"kind": "report_preference", "scope": "personal",
         "value": {"sections": ["已完成", "阻塞", "下一步"]},
         "evidence": "所有项目的周报以后按完成、阻塞、下一步写"}]})
    r = send(c, t["id"], "所有项目的周报以后按完成、阻塞、下一步写")
    assert r.json()["result"]["status"] == "applied"
    mem = memories(c, p["id"])
    assert mem["effective_report_preference"]["project_id"] is None
    assert mem["effective_report_preference"]["value"]["sections"] == ["已完成", "阻塞", "下一步"]
    run(c.aclose())


def test_progress_question_noop_with_answer(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    fake.push({"reply_text": "先做登录（消息#1）。", "updates": [
        {"kind": "decision", "item_key": "order", "value": {"text": "先做登录", "reason": "依赖最少"},
         "evidence": "先做登录"}]})
    send(c, t["id"], "先做登录，因为依赖最少")
    fake.push({"reply_text": "当前优先：登录。之前先做登录是因为依赖最少（消息#1）。", "updates": []})
    r = send(c, t["id"], "这个项目现在做到哪了？之前为什么先做登录？")
    assert r.json()["result"]["status"] == "noop"
    assert "依赖最少" in r.json()["assistant_message"]["content"]
    run(c.aclose())


def test_reply_when_target_state_changed(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    # 建立两个任务与一次澄清
    fake.push({"reply_text": "已记录。", "updates": [
        {"kind": "task", "item_key": "a", "value": {"title": "任务A"}, "evidence": "任务A"},
        {"kind": "task", "item_key": "b", "value": {"title": "任务B"}, "evidence": "任务B"}]})
    send(c, t["id"], "建任务A和任务B")
    mem = memories(c, p["id"])
    ia = next(i for i in mem["items"] if i["item_key"] == "a")
    ib = next(i for i in mem["items"] if i["item_key"] == "b")
    fake.push({"reply_text": "做哪个？", "updates": [],
               "clarification": {"question": "接下来做任务A还是任务B？",
                                 "options": [{"item_id": ia["id"], "label": "任务A"},
                                             {"item_id": ib["id"], "label": "任务B"}],
                                 "kind": "focus_target"}})
    r = send(c, t["id"], "接下来做一个任务")
    orig_id = r.json()["event"]["id"]
    # 期间任务A被取消
    fake.push({"reply_text": "已取消任务A。", "updates": [
        {"kind": "task", "item_id": ia["id"], "value": {"status": "cancelled"},
         "evidence": "取消任务A"}]})
    send(c, t["id"], "取消任务A")
    # 补答选择已取消的任务A：界面提供最新情况供确认
    fake.push({"reply_text": "设为优先任务A。", "updates": [
        {"kind": "focus", "value": {"task_id": ia["id"]}, "evidence": "任务A"}]})
    r2 = send(c, t["id"], "任务A", reply_to=orig_id)
    res = r2.json()["result"]
    assert res["status"] == "needs_clarification"
    assert "已取消" in res["clarification"]["question"]
    assert all(o["item_id"] != ia["id"] for o in res["clarification"]["options"])
    # 原事件仍未解决，可继续补答
    events = run(c.get(f"/api/threads/{t['id']}/messages")).json()["events"]
    assert next(e for e in events if e["id"] == orig_id)["status"] == "needs_clarification"
    run(c.aclose())


def test_model_check_endpoint(env):
    app, fake, root = env
    c, p, t = setup_project(env)
    r = run(c.post("/api/model/check"))
    assert r.json()["ok"] is True
    s = run(c.get("/api/model/status"))
    assert s.json()["configured"] is True
    run(c.aclose())
