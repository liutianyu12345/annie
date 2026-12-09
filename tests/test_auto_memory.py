"""阶段二验收（V2 管线）：自动记忆、澄清补答、故障注入（AC-01 / AC-02 / AC-05）。

V2：回复自由文本＋judge 提取；测试用 sync_fallback 使 judge 内联，断言读事件状态。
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
    app.state.store.data["extraction_mode"] = "sync_fallback"
    app.state.store.data["streaming"] = "off"
    return app, fake, root


def setup(env):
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
        return await c.post(f"/api/threads/{tid}/messages", json={
            "request_id": request_id or rid(), "content": content,
            "reply_to_event_id": reply_to})
    return run(_())


def state(c, tid):
    """sync_fallback 下 judge 已内联完成；返回 (events, turns, messages)。"""
    d = run(c.get(f"/api/threads/{tid}/messages")).json()
    return d["events"], d["turns"], d["messages"]


def last_event(c, tid):
    evs, _, _ = state(c, tid)
    return evs[-1] if evs else None


def memories(c, pid):
    return run(c.get(f"/api/projects/{pid}/memories")).json()


def test_ac02_clarification_and_reply(env):
    app, fake, root = env
    c, p, ta = setup(env)
    pid = p["id"]
    fake.push({"updates": [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"},
         "evidence": "先做登录"},
        {"kind": "task", "item_key": "csv-export", "value": {"title": "CSV 导出"},
         "evidence": "CSV 导出"},
        {"kind": "task", "item_key": "pdf-export", "value": {"title": "PDF 导出"},
         "evidence": "PDF 导出"},
        {"kind": "focus", "value": {"task_key": "login"}, "evidence": "先做登录"}]})
    r1 = send(c, ta["id"], "先做登录，之后做 CSV 导出和 PDF 导出")
    assert r1.status_code == 200
    assert last_event(c, ta["id"])["status"] == "applied"
    mem = memories(c, pid)
    focus = next(i for i in mem["items"] if i["kind"] == "focus")
    login = next(i for i in mem["items"] if i["item_key"] == "login")
    assert focus["value"]["task_id"] == login["id"]

    tb = run(c.post(f"/api/projects/{pid}/threads")).json()

    def ambiguous(payload):
        tasks = {m["item_key"]: m for m in payload["current_memories"] if m["kind"] == "task"}
        return {"updates": [{"kind": "task", "item_id": tasks["login"]["id"],
                             "value": {"status": "done"}, "evidence": "登录完成了"}],
                "clarifications": [{"question": "接下来做 CSV 导出，还是 PDF 导出？",
                                    "options": [
                                        {"item_id": tasks["csv-export"]["id"], "label": "CSV 导出"},
                                        {"item_id": tasks["pdf-export"]["id"], "label": "PDF 导出"}],
                                    "kind": "focus_target"}]}
    fake.push(ambiguous)
    r2 = send(c, tb["id"], "登录完成了，接下来做导出")
    ev2 = last_event(c, tb["id"])
    assert ev2["status"] == "needs_clarification"
    res2 = ev2["result"]
    assert any(a["kind"] == "task" and a["value"]["status"] == "done" for a in res2["applied"])
    assert any(a.get("auto_cleared") for a in res2["applied"])
    orig_event_id = ev2["id"]
    assert next(i for i in memories(c, pid)["items"] if i["kind"] == "focus")["value"]["task_id"] is None

    def reply_fn(payload):
        tasks = {m["item_key"]: m for m in payload["current_memories"] if m["kind"] == "task"}
        return {"updates": [{"kind": "focus", "value": {"task_id": tasks["csv-export"]["id"]},
                             "evidence": "CSV 导出"}]}
    fake.push(reply_fn)
    reply_rid = rid()
    r3 = send(c, tb["id"], "CSV 导出", request_id=reply_rid, reply_to=orig_event_id)
    ev3 = last_event(c, tb["id"])
    assert ev3["status"] == "applied"
    assert ev3["result"].get("resolved_event_id") == orig_event_id
    mem3 = memories(c, pid)
    csv = next(i for i in mem3["items"] if i["item_key"] == "csv-export")
    focus3 = next(i for i in mem3["items"] if i["kind"] == "focus")
    assert focus3["value"]["task_id"] == csv["id"]
    assert focus3["source"]["reply_to_event_id"] == orig_event_id
    assert focus3["source"]["original_question"]["question"] == "接下来做 CSV 导出，还是 PDF 导出？"

    tc = run(c.post(f"/api/projects/{pid}/threads")).json()
    assert next(i for i in memories(c, pid)["items"] if i["kind"] == "focus")["value"]["task_id"] == csv["id"]

    r3b = send(c, tb["id"], "CSV 导出", request_id=reply_rid, reply_to=orig_event_id)
    assert r3b.json()["replayed"] is True
    versions = run(c.get(f"/api/memories/{focus3['id']}/versions")).json()["versions"]
    assert len(versions) == 3
    evs, _, _ = state(c, tb["id"])
    assert next(e for e in evs if e["id"] == orig_event_id)["status"] == "resolved"
    run(c.aclose())


def test_ac05_model_failures_keep_pending_and_retry(env):
    app, fake, root = env
    c, p, t = setup(env)
    request_id = rid()
    judge_out = {"updates": [{"kind": "task", "item_key": "login",
                              "value": {"title": "登录", "status": "done"},
                              "evidence": "登录完成了"}]}
    fake.push(ServiceError("auth_error", "模型服务拒绝了认证或访问请求", 502))
    r = send(c, t["id"], "登录完成了", request_id=request_id)
    body = r.json()
    assert body["event"]["status"] == "pending"
    assert body["result"]["last_error"]["code"] == "auth_error"
    assert memories(c, p["id"])["items"] == []

    fake.push(ServiceError("rate_limited", "模型服务暂时无法完成请求", 503, retryable=True))
    r2 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert r2.json()["result"]["last_error"]["code"] == "rate_limited"

    fake.push(judge_out)
    r3 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert last_event(c, t["id"])["status"] == "applied"
    assert memories(c, p["id"])["items"][0]["value"]["status"] == "done"

    r4 = send(c, t["id"], "登录完成了", request_id=request_id)
    assert r4.json()["replayed"] is True
    r5 = send(c, t["id"], "别的内容", request_id=request_id)
    assert r5.status_code == 409
    assert r5.json()["error"]["code"] == "request_conflict"
    run(c.aclose())


def test_invalid_structured_judge_output_rejected(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"unexpected": "shape"})
    r = send(c, t["id"], "记录一个决定")
    _, turns, _ = state(c, t["id"])
    assert turns[-1]["status"] == "failed"
    assert last_event(c, t["id"])["status"] == "pending"
    assert memories(c, p["id"])["items"] == []
    # 重试提取入口
    ev = last_event(c, t["id"])
    fake.push({"updates": []})
    rr = run(c.post(f"/api/events/{ev['id']}/retry-extraction"))
    assert rr.json()["ok"] is True
    _, turns2, _ = state(c, t["id"])
    assert turns2[-1]["status"] == "judged"
    run(c.aclose())


def test_evidence_must_quote_user_else_review(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "task", "item_key": "x", "value": {"title": "X"},
                            "evidence": "用户没说过的话"}]})
    send(c, t["id"], "今天天气不错")
    assert memories(c, p["id"])["items"] == []
    rv = run(c.get("/api/review")).json()
    assert rv["pending"] == 1
    assert rv["items"][0]["pending_reason"] == "证据不足"
    run(c.aclose())


def test_candidate_scope_enforced_via_review(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "task", "item_id": 99999,
                            "value": {"status": "done"}, "evidence": "完成"}]})
    send(c, t["id"], "完成任务")
    assert memories(c, p["id"])["items"] == []
    assert run(c.get("/api/review")).json()["pending"] == 1
    run(c.aclose())


def test_personal_preference_via_judge(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "report_preference", "scope": "personal",
                            "value": {"sections": ["已完成", "阻塞", "下一步"]},
                            "evidence": "所有项目的周报以后按完成、阻塞、下一步写"}]})
    send(c, t["id"], "所有项目的周报以后按完成、阻塞、下一步写")
    mem = memories(c, p["id"])
    assert mem["effective_report_preference"]["project_id"] is None
    assert mem["effective_report_preference"]["value"]["sections"] == ["已完成", "阻塞", "下一步"]
    run(c.aclose())


def test_progress_question_reply_free_text(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "decision", "item_key": "order",
                            "value": {"text": "先做登录", "reason": "依赖最少"},
                            "evidence": "先做登录"}]})
    send(c, t["id"], "先做登录，因为依赖最少")
    fake.push("当前优先：登录。之前先做登录是因为依赖最少（消息#1）。")
    fake.push({"updates": []})
    r = send(c, t["id"], "这个项目现在做到哪了？之前为什么先做登录？")
    assert "依赖最少" in r.json()["assistant_message"]["content"]
    _, turns, _ = state(c, t["id"])
    assert turns[-1]["status"] == "judged"
    run(c.aclose())


def test_reply_when_target_state_changed(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [
        {"kind": "task", "item_key": "a", "value": {"title": "任务A"}, "evidence": "任务A"},
        {"kind": "task", "item_key": "b", "value": {"title": "任务B"}, "evidence": "任务B"}]})
    send(c, t["id"], "建任务A和任务B")
    mem = memories(c, p["id"])
    ia = next(i for i in mem["items"] if i["item_key"] == "a")
    ib = next(i for i in mem["items"] if i["item_key"] == "b")
    fake.push({"clarifications": [{"question": "接下来做任务A还是任务B？",
                                   "options": [{"item_id": ia["id"], "label": "任务A"},
                                               {"item_id": ib["id"], "label": "任务B"}],
                                   "kind": "focus_target"}]})
    r = send(c, t["id"], "接下来做一个任务")
    orig_id = last_event(c, t["id"])["id"]
    fake.push({"updates": [{"kind": "task", "item_id": ia["id"],
                            "value": {"status": "cancelled"}, "evidence": "取消任务A"}]})
    send(c, t["id"], "取消任务A")
    fake.push({"updates": [{"kind": "focus", "value": {"task_id": ia["id"]},
                            "evidence": "任务A"}]})
    r2 = send(c, t["id"], "任务A", reply_to=orig_id)
    ev = last_event(c, t["id"])
    assert ev["status"] == "needs_clarification"
    assert "不能作为优先事项" in ev["result"]["clarification"]["question"]
    assert all(o["item_id"] != ia["id"] for o in ev["result"]["clarification"]["options"])
    evs, _, _ = state(c, t["id"])
    assert next(e for e in evs if e["id"] == orig_id)["status"] == "needs_clarification"
    run(c.aclose())


def test_model_check_endpoint(env):
    app, fake, root = env
    c, p, t = setup(env)
    r = run(c.post("/api/model/check"))
    assert r.json()["ok"] is True
    s = run(c.get("/api/model/status"))
    assert s.json()["configured"] is True
    run(c.aclose())


def test_async_judge_not_block_reply(env):
    """async 模式：回复先落库，judge 异步完成（轮询 turns 判定）。"""
    app, fake, root = env
    app.state.store.data["extraction_mode"] = "async"
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "task", "item_key": "x", "value": {"title": "X"},
                            "evidence": "建X"}]})

    async def _():
        r = await c.post(f"/api/threads/{t['id']}/messages",
                         json={"request_id": rid(), "content": "建X"})
        assert r.json()["result"]["status"] in ("replied", "judging", "judged")
        for _ in range(200):
            d = (await c.get(f"/api/threads/{t['id']}/messages")).json()
            if d["turns"] and d["turns"][-1]["status"] in ("judged", "failed"):
                break
            await asyncio.sleep(0.02)
        assert d["turns"][-1]["status"] == "judged"
        mem = (await c.get(f"/api/projects/{p['id']}/memories")).json()
        assert any(i["item_key"] == "x" for i in mem["items"])
        await c.aclose()
    run(_())


def test_async_judge_sse_notified(env):
    """真实回环服务器：thread SSE 推送 judged（ASGITransport 不支持 SSE 断连检测）。"""
    from test_reports import _start_live_server
    app, fake, root = env
    app.state.store.data["extraction_mode"] = "async"
    c0, p, t = setup(env)
    run(c0.aclose())
    fake.push({"updates": [{"kind": "task", "item_key": "x", "value": {"title": "X"},
                            "evidence": "建X"}]})
    server, thread, base = _start_live_server(app)

    async def _():
        async with httpx.AsyncClient(base_url=base, timeout=30) as c:
            events = []
            async with c.stream("GET", f"/api/threads/{t['id']}/events") as resp:
                import json as _j

                async def reader():
                    async for line in resp.aiter_lines():
                        if line.startswith("data:"):
                            events.append(_j.loads(line[5:]))
                            if any(e.get("type") == "judged" for e in events):
                                return
                reader_task = asyncio.create_task(reader())
                await asyncio.sleep(0.3)
                await c.post(f"/api/threads/{t['id']}/messages",
                             json={"request_id": rid(), "content": "建X"})
                await asyncio.wait_for(reader_task, timeout=15)
            assert any(e.get("type") == "judged" for e in events)
    try:
        run(_())
    finally:
        server.should_exit = True
        thread.join(timeout=10)
