"""修复文档专项验收：会话模型、软删除、逐条回执、设置、流式与停止、重新分析、报告并发。"""
from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest

from backend import analysis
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
    app.state.store.data["streaming"] = "off"
    app.state.store.data["extraction_mode"] = "sync_fallback"
    return app, fake, root


def setup(env):
    app, fake, root = env

    async def _():
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        p = (await c.post("/api/projects", json={"name": "示例", "root_path": str(root)})).json()
        t = (await c.post(f"/api/projects/{p['id']}/threads")).json()
        return c, p, t
    return run(_())


def send(c, tid, content, **kw):
    return run(c.post(f"/api/threads/{tid}/messages",
                      json={"request_id": kw.get("request_id") or rid(),
                            "content": content,
                            "reply_to_event_id": kw.get("reply_to")}))


def messages(c, tid):
    return run(c.get(f"/api/threads/{tid}/messages")).json()


def provider(c, pid="p1"):
    return run(c.post("/api/providers", json={
        "id": pid, "name": pid, "base_url": "https://a.example/v1",
        "api_key": "sk-test-1234567890abcd", "models": [{"id": "m1"}, {"id": "m2"}]}))


# ---------- 会话模型 ----------

def test_thread_model_override_and_inherit(env):
    app, fake, root = env
    c, p, t = setup(env)
    provider(c)
    tid = t["id"]
    r = run(c.patch(f"/api/threads/{tid}/model",
                    json={"model_override": {"provider_id": "p1", "model_id": "m2"}}))
    assert r.status_code == 200
    body = r.json()
    assert body["model_override"] == {"provider_id": "p1", "model_id": "m2"}
    assert body["effective_model"]["source"] == "thread"
    threads = run(c.get(f"/api/projects/{p['id']}/threads")).json()["threads"]
    assert threads[0]["effective_model"]["model_id"] == "m2"
    # 继承默认
    r2 = run(c.patch(f"/api/threads/{tid}/model", json={"model_override": None}))
    assert r2.json()["model_override"] is None
    assert r2.json()["effective_model"]["source"] in ("role", "env", "thread")
    # 无效模型拒绝
    bad = run(c.patch(f"/api/threads/{tid}/model",
                      json={"model_override": {"provider_id": "p1", "model_id": "nope"}}))
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_model"
    # 新建会话时携带选择
    t2 = run(c.post(f"/api/projects/{p['id']}/threads",
                    json={"reply_provider_id": "p1", "reply_model_id": "m1"})).json()
    assert t2["model_override"]["model_id"] == "m1"


def test_thread_delete_soft_and_busy(env):
    app, fake, root = env
    c, p, t = setup(env)

    async def _():
        fake.complete_text_stream = hanging_stream_factory()
        app.state.store.data["streaming"] = "on"
        fake.push("慢回复")
        post = await c.post(f"/api/threads/{t['id']}/messages",
                            json={"request_id": rid(), "content": "问一下"})
        assert post.status_code == 200
        info = post.json()
        busy = await c.delete(f"/api/threads/{t['id']}")
        assert busy.status_code == 409
        stop = await c.post(f"/api/threads/{t['id']}/turns/{info['turn_id']}/stop",
                            json={"attempt_id": info["attempt_id"]})
        assert stop.status_code == 200
        for _ in range(200):
            d = await c.get(f"/api/threads/{t['id']}/messages")
            if d.json()["turns"][-1]["status"] in ("failed", "judged"):
                break
            await asyncio.sleep(0.02)
        await asyncio.gather(*app.state.turn_tasks.values(), return_exceptions=True)
        t2 = (await c.post(f"/api/projects/{p['id']}/threads")).json()
        d = await c.delete(f"/api/threads/{t['id']}")
        assert d.status_code == 204
        threads = (await c.get(f"/api/projects/{p['id']}/threads")).json()["threads"]
        assert all(x["id"] != t["id"] for x in threads)
        assert (await c.get(f"/api/threads/{t['id']}/messages")).status_code == 404
        assert (await c.delete(f"/api/threads/{t['id']}")).status_code == 204
        assert (await c.delete("/api/threads/9999")).status_code == 404
        app.state.store.data["streaming"] = "off"
        await c.aclose()
    run(_())


def hanging_stream_factory():
    async def hanging_stream(system, user, *, task_id=None, max_tokens=2000, meta=None,
                             on_delta=None):
        if on_delta:
            await on_delta("片段一")
        await asyncio.sleep(30)
        return "片段一完成"
    return hanging_stream


# ---------- 逐条回执 ----------

def test_receipts_for_memory_profile_review_and_noop(env):
    app, fake, root = env
    c, p, t = setup(env)
    fake.push({"updates": [{"kind": "task", "item_key": "login",
                            "value": {"title": "登录", "status": "doing"},
                            "evidence": "登录做完了"}],
               "profile_claims": [
                   {"dimension": "fact", "claim_key": "learning-python",
                    "text": "正在学习 Python", "evidence": "我在学 Python"},
                   {"dimension": "fact", "claim_key": "python-level",
                    "text": "Python 熟练度为新手", "evidence": "我还是新手",
                    "confidence": "medium"}]})
    r = send(c, t["id"], "我在学 Python，我还是新手；登录做完了")
    assert r.status_code == 200
    data = messages(c, t["id"])
    turn = data["turns"][-1]
    types = [x["type"] for x in turn["receipts"]]
    assert "memory" in types and "profile" in types and "review" in types
    assert turn["receipts"][0]["scope"] == "project"
    event = data["events"][-1]
    ext = event["result"]["extraction"]
    assert ext["project_applied"] == 1
    assert ext["profile_applied"] == 1
    assert ext["review_queued"] == 1
    # 无提取 → noop 收尾且无回执
    fake.push({"updates": []})
    send(c, t["id"], "你好")
    data2 = messages(c, t["id"])
    assert data2["events"][-1]["status"] == "noop"
    assert data2["events"][-1]["result"]["extraction"]["noop"] is True
    assert data2["turns"][-1]["receipts"] == []


def test_auto_learn_off(env):
    app, fake, root = env
    c, p, t = setup(env)
    run(c.put("/api/settings", json={"auto_learn": False}))
    r = send(c, t["id"], "我在学 Python")
    data = messages(c, t["id"])
    assert data["events"][-1]["status"] == "noop"
    assert data["events"][-1]["result"]["auto_learn_disabled"] is True
    receipts = data["turns"][-1]["receipts"]
    assert receipts and receipts[0]["reason"] == "auto_learn_disabled"


# ---------- 设置 ----------

def test_settings_defaults_and_validation(env):
    app, fake, root = env
    c, p, t = setup(env)
    s = run(c.get("/api/settings")).json()
    assert s["streaming"] == "off"  # fixture 覆盖默认 on
    assert s["tone"] == "natural"
    assert s["data_dir"]
    r = run(c.put("/api/settings", json={
        "nickname": "小安", "tone": "professional", "verbosity": "concise",
        "streaming": "off", "send_key": "ctrl_enter", "use_profile": False}))
    assert r.json()["nickname"] == "小安"
    assert r.json()["tone"] == "professional"
    bad = run(c.put("/api/settings", json={"tone": "angry"}))
    assert bad.status_code == 400


# ---------- 重新分析 ----------

def test_reanalysis_project_and_all_scope(env):
    app, fake, root = env
    c, p, t = setup(env)
    # 只写用户消息，不经过 judge
    conn = app.state.conn
    ms_receive(conn, t["id"], "登录做完了，先做导出")
    ms_receive(conn, t["id"], "我在学 Python，我还是新手")

    async def _():
        fake.push({"updates": [{"kind": "task", "item_key": "login",
                                "value": {"title": "登录", "status": "done"},
                                "evidence": "登录做完了"}],
                   "profile_claims": []})
        fake.push({"updates": [], "profile_claims": []})
        await c.post("/api/memory/analysis",
                     json={"scope": "project", "project_id": p["id"]})
        for _ in range(300):
            d = (await c.get(
                f"/api/memory/analysis?project_id={p['id']}&scope=project")).json()
            if d["job"]["status"] in ("done", "failed"):
                break
            await asyncio.sleep(0.02)
        assert d["job"]["status"] == "done", d
        mems = (await c.get(f"/api/projects/{p['id']}/memories")).json()["items"]
        assert any(m["item_key"] == "login" and m["value"]["status"] == "done"
                   for m in mems)
        # 全库画像分析（两条历史消息按顺序消费脚本）
        fake.push({"updates": [], "profile_claims": []})
        fake.push({"updates": [], "profile_claims": [
            {"dimension": "fact", "claim_key": "learning-python",
             "text": "正在学习 Python", "evidence": "我在学 Python"}]})
        await c.post("/api/memory/analysis", json={"scope": "all"})
        for _ in range(300):
            d2 = (await c.get("/api/memory/analysis?scope=all")).json()
            if d2["job"]["status"] in ("done", "failed"):
                break
            await asyncio.sleep(0.02)
        assert d2["job"]["status"] == "done", d2
        claims = (await c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
        assert any(x["claim_key"] == "learning-python" for x in claims)
        counts = (await c.get("/api/memory/analysis?scope=all")).json()["counts"]
        assert counts["analyzed"] >= 1
        await c.aclose()
    run(_())


def ms_receive(conn, tid, content):
    from backend import memory_service as ms
    recv = ms.receive_chat(conn, tid, content, rid())
    ms.add_message(conn, tid, "assistant", "收到。")
    conn.execute("UPDATE turns SET status='replied' WHERE 0")
    return recv


# ---------- 流式与停止 ----------

def test_streaming_post_returns_turn_and_completes(env):
    app, fake, root = env
    c, p, t = setup(env)
    app.state.store.data["streaming"] = "on"

    async def slow_stream(system, user, *, task_id=None, max_tokens=2000, meta=None,
                          on_delta=None):
        if on_delta:
            await on_delta("第一段。")
            await asyncio.sleep(0.05)
            await on_delta("第二段。")
        return "第一段。第二段。"

    async def _():
        fake.complete_text_stream = slow_stream
        fake.push({"updates": []})
        r = await c.post(f"/api/threads/{t['id']}/messages",
                         json={"request_id": rid(), "content": "讲个故事"})
        body = r.json()
        assert body["streaming"] is True
        assert body["turn_id"]
        for _ in range(300):
            d = (await c.get(f"/api/threads/{t['id']}/messages")).json()
            if d["turns"][-1]["status"] in ("judged", "failed"):
                break
            await asyncio.sleep(0.02)
        assert d["turns"][-1]["status"] == "judged"
        assistant = [m for m in d["messages"] if m["role"] == "assistant"]
        assert assistant and assistant[-1]["content"] == "第一段。第二段。"
        app.state.store.data["streaming"] = "off"
        await c.aclose()
    run(_())


def test_stop_generation_and_retry(env):
    app, fake, root = env
    c, p, t = setup(env)
    app.state.store.data["streaming"] = "on"

    async def _():
        fake.complete_text_stream = hanging_stream_factory()
        r = await c.post(f"/api/threads/{t['id']}/messages",
                         json={"request_id": rid(), "content": "慢慢写"})
        info = r.json()
        await asyncio.sleep(0.05)  # 让首段增量到达后再停止
        stop = await c.post(f"/api/threads/{t['id']}/turns/{info['turn_id']}/stop",
                            json={"attempt_id": info["attempt_id"]})
        assert stop.status_code == 200
        for _ in range(300):
            d = (await c.get(f"/api/threads/{t['id']}/messages")).json()
            if d["turns"][-1]["status"] in ("failed", "judged", "replied"):
                break
            await asyncio.sleep(0.02)
        assert d["turns"][-1]["stop_reason"] == "stopped"
        for _ in range(100):
            d = (await c.get(f"/api/threads/{t['id']}/messages")).json()
            if any(m["role"] == "assistant" and "片段一" in m["content"]
                   for m in d["messages"]):
                break
            await asyncio.sleep(0.02)
        assert any(m["role"] == "assistant" and "片段一" in m["content"]
                   for m in d["messages"])
        request_id = d["turns"][-1]["request_id"]

        async def fast_stream(system, user, *, task_id=None, max_tokens=2000, meta=None,
                              on_delta=None):
            if on_delta:
                await on_delta("完整回复")
            return "完整回复"

        fake.complete_text_stream = fast_stream
        fake.push({"updates": []})
        r2 = await c.post(f"/api/threads/{t['id']}/messages",
                          json={"request_id": request_id, "content": "慢慢写"})
        for _ in range(300):
            d2 = (await c.get(f"/api/threads/{t['id']}/messages")).json()
            if d2["turns"][-1]["status"] in ("judged", "failed"):
                break
            await asyncio.sleep(0.02)
        assistants = [m for m in d2["messages"] if m["role"] == "assistant"]
        assert len(assistants) == 1
        assert assistants[0]["content"] == "完整回复"
        app.state.store.data["streaming"] = "off"
        await c.aclose()
    run(_())


# ---------- 搜索 / 手动添加记忆 ----------

def test_search_across_projects_and_manual_memory(env):
    app, fake, root = env
    c, p, t = setup(env)
    conn = app.state.conn
    ms_receive(conn, t["id"], "我在学 Python，先做登录")
    root2 = root.parent / "proj2"
    root2.mkdir()
    p2 = run(c.post("/api/projects", json={"name": "项目二", "root_path": str(root2)})).json()
    t2 = run(c.post(f"/api/projects/{p2['id']}/threads")).json()
    ms_receive(conn, t2["id"], "Python 导出脚本先放着")
    # 跨项目搜索：项目名、会话内容
    s = run(c.get("/api/search?q=Python")).json()
    ids = {x["id"] for x in s["threads"]}
    assert t["id"] in ids and t2["id"] in ids
    assert any(x["name"] == "项目二" for x in run(c.get("/api/search?q=项目二")).json()["projects"])
    # 手动添加项目任务
    r = run(c.post(f"/api/projects/{p['id']}/memories",
                   json={"kind": "task", "value": {"title": "手动任务", "status": "todo"}}))
    assert r.status_code == 201
    mems = run(c.get(f"/api/projects/{p['id']}/memories")).json()["items"]
    assert any(m["value"].get("title") == "手动任务" for m in mems)
    # 个人周报偏好
    r2 = run(c.post(f"/api/projects/{p['id']}/memories",
                    json={"kind": "report_preference", "scope": "personal",
                          "value": {"sections": ["进展", "风险"]}}))
    assert r2.status_code == 201
    # 非法作用范围
    bad = run(c.post(f"/api/projects/{p['id']}/memories",
                     json={"kind": "task", "scope": "personal",
                           "value": {"title": "x", "status": "todo"}}))
    assert bad.status_code == 400
    # 手动添加个人画像
    r3 = run(c.post("/api/profile", json={"dimension": "habit", "text": "习惯用表格看对比"}))
    assert r3.status_code == 201
    claims = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
    assert any(x["text"] == "习惯用表格看对比" for x in claims)


# ---------- 项目删除 ----------

def test_project_delete_soft_and_restore(env):
    app, fake, root = env
    c, p, t = setup(env)
    conn = app.state.conn
    ms_receive(conn, t["id"], "项目进行中的会话")
    conn.execute("""INSERT INTO turns(thread_id, request_id, event_id, status,
                    created_at, updated_at) VALUES(?, 'rp', NULL, 'judging', 1, 1)""",
                 (t["id"],))
    busy = run(c.delete(f"/api/projects/{p['id']}"))
    assert busy.status_code == 409
    conn.execute("UPDATE turns SET status='judged' WHERE thread_id=?", (t["id"],))
    d = run(c.delete(f"/api/projects/{p['id']}"))
    assert d.status_code == 204
    assert all(x["id"] != p["id"] for x in run(c.get("/api/projects")).json()["projects"])
    assert run(c.get(f"/api/projects/{p['id']}/memories")).status_code == 404
    assert run(c.get(f"/api/threads/{t['id']}/messages")).status_code == 404
    assert run(c.delete(f"/api/projects/{p['id']}")).status_code == 404
    # 同目录重新添加恢复原项目
    again = run(c.post("/api/projects", json={"name": "示例", "root_path": str(root)}))
    assert again.status_code == 201
    assert again.json()["id"] == p["id"]
    assert run(c.get(f"/api/projects/{p['id']}/memories")).status_code == 200


# ---------- 周报并发读取与终态 ----------

def test_report_status_always_readable_during_run(env, tmp_path):
    from backend import memory_service as ms_mod
    from backend.main import create_app as _create
    from sample_project import make_sample_project
    from test_reports import PLAN1, plan2, draft_fn, push_report_script

    fake = FakeModelClient()
    app = _create(data_dir=tmp_path / "data", model_client=fake)
    root = make_sample_project(tmp_path / "proj")
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def _():
        p = (await c.post("/api/projects", json={"name": "p", "root_path": str(root)})).json()
        conn = app.state.conn
        t = ms_mod.create_thread(conn, p["id"])
        recv = ms_mod.receive_chat(conn, t["id"], "登录完成了", rid())
        ms_mod.commit_changes(conn, recv["event"]["id"], p["id"], [
            {"kind": "task", "item_key": "login",
             "value": {"title": "登录", "status": "done", "completed_on": "2026-12-02"}}])
        push_report_script(fake)
        r = await c.post(f"/api/projects/{p['id']}/reports",
                         json={"request_id": rid(), "start_date": "2026-12-01",
                               "end_date": "2026-12-08"})
        run_id = r.json()["id"]
        statuses = set()
        for _ in range(300):
            resp = await c.get(f"/api/runs/{run_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert "status" in body and body["status"] in (
                "queued", "running", "succeeded", "failed")
            statuses.add(body["status"])
            if body["status"] in ("succeeded", "failed"):
                break
            await asyncio.sleep(0.01)
        assert body["status"] == "succeeded"
        f = await c.get(f"/api/runs/{run_id}/file")
        assert f.status_code == 200
        assert "完成" in f.json()["markdown"] or "已" in f.json()["markdown"]
        await c.aclose()
    run(_())
