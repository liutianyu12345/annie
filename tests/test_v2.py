"""V2 专项验收：画像层、审核队列、providers/DPAPI、计量、迁移、原地重试、标题。"""
from __future__ import annotations

import asyncio
import json
import uuid

import httpx
import pytest

from backend import db, profile, review
from backend import memory_service as ms
from backend.main import create_app
from backend.providers import ProviderStore, dpapi_protect, dpapi_unprotect
from backend.usage import Metering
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
    return app, fake, root, tmp_path


def setup(env):
    app, fake, root, tmp = env

    async def _():
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        p = (await c.post("/api/projects", json={"name": "示例", "root_path": str(root)})).json()
        t = (await c.post(f"/api/projects/{p['id']}/threads")).json()
        return c, p, t
    return run(_())


def send(c, tid, content, **kw):
    return run(c.post(f"/api/threads/{tid}/messages",
                      json={"request_id": kw.get("request_id") or rid(),
                            "content": content,
                            "reply_to_event_id": kw.get("reply_to")}))


# ---------- 画像层 ----------

def test_profile_learn_reinforce_supersede_and_retrieval(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    fake.push({"profile_claims": [{"dimension": "preference", "claim_key": "export-format",
                                   "text": "偏好 CSV 导出", "evidence": "我喜欢 CSV"}]})
    send(c, t["id"], "我喜欢 CSV")
    claims = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
    assert len(claims) == 1 and claims[0]["frequency"] == 1
    # 同会话重复不强化；新会话强化
    fake.push({"profile_claims": [{"dimension": "preference", "claim_key": "export-format",
                                   "text": "偏好 CSV 导出", "evidence": "我喜欢 CSV"}]})
    send(c, t["id"], "我喜欢 CSV")
    claims = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
    assert claims[0]["frequency"] == 1
    t2 = run(c.post(f"/api/projects/{p['id']}/threads")).json()
    fake.push({"profile_claims": [{"dimension": "preference", "claim_key": "export-format",
                                   "text": "偏好 CSV 导出", "evidence": "我喜欢 CSV"}]})
    send(c, t2["id"], "我喜欢 CSV")
    claims = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
    assert claims[0]["frequency"] == 2
    # 更正取代旧版本
    fake.push({"profile_claims": [{"dimension": "preference", "claim_key": "export-format",
                                   "text": "偏好 PDF 导出", "evidence": "改为 PDF"}]})
    send(c, t2["id"], "改为 PDF")
    claims = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]
    assert claims[0]["text"] == "偏好 PDF 导出" and claims[0]["version"] == 2
    vers = run(c.get(f"/api/profile/{claims[0]['id']}/versions")).json()["versions"]
    assert [v["version"] for v in vers] == [2, 1]
    # FTS 检索：相关命中 / 无关不召回
    ctx = run(c.get(f"/api/profile/context?thread_id={t2['id']}&query=导出格式用 PDF")).json()
    assert any(c_["text"] == "偏好 PDF 导出" for c_ in ctx["injected"])
    ctx2 = run(c.get(f"/api/profile/context?thread_id={t2['id']}&query=今天天气")).json()
    assert ctx2["injected"] == []
    assert any(n["reason"] == "与本轮消息无检索命中" for n in ctx2["not_recalled"])
    run(c.aclose())


def test_profile_low_confidence_and_sensitive_go_review(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    fake.push({"profile_claims": [
        {"dimension": "habit", "claim_key": "night-owl", "text": "习惯深夜写代码",
         "evidence": "我可能习惯深夜写代码", "confidence": "medium"},
        {"dimension": "fact", "claim_key": "health", "text": "有高血压",
         "evidence": "我有高血压", "sensitive": True}]})
    send(c, t["id"], "我可能习惯深夜写代码；我有高血压")
    rv = run(c.get("/api/review")).json()
    assert rv["pending"] == 2
    reasons = {i["pending_reason"] for i in rv["items"]}
    assert reasons == {"低置信", "敏感候选"}
    assert run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"] == []
    # 批准一条 → 生效；拒绝一条 → 防复活
    low = next(i for i in rv["items"] if i["pending_reason"] == "低置信")
    sens = next(i for i in rv["items"] if i["pending_reason"] == "敏感候选")
    r = run(c.post(f"/api/review/{low['id']}/decide", json={"action": "approve"}))
    assert r.json()["status"] == "approved"
    assert len(run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"]) == 1
    run(c.post(f"/api/review/{sens['id']}/decide", json={"action": "reject"}))
    fake.push({"profile_claims": [{"dimension": "fact", "claim_key": "health",
                                   "text": "有高血压", "evidence": "我有高血压",
                                   "sensitive": True}]})
    send(c, t["id"], "我有高血压")
    assert run(c.get("/api/review")).json()["pending"] == 0  # 被拒绝候选不复活
    run(c.aclose())


def test_manual_review_mode_routes_all(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    run(c.put("/api/settings", json={"review_mode": "manual"}))
    fake.push({"updates": [{"kind": "task", "item_key": "x", "value": {"title": "X"},
                            "evidence": "建X"}]})
    send(c, t["id"], "建X")
    assert run(c.get("/api/review")).json()["pending"] == 1
    assert run(c.get(f"/api/projects/{p['id']}/memories")).json()["items"] == []
    rv = run(c.get("/api/review")).json()["items"][0]
    run(c.post(f"/api/review/{rv['id']}/decide", json={"action": "approve"}))
    assert len(run(c.get(f"/api/projects/{p['id']}/memories")).json()["items"]) == 1
    run(c.aclose())


def test_review_scope_and_processed_detail(env):
    app, _, _, tmp = env
    c, first, _ = setup(env)
    other_root = tmp / "other"
    other_root.mkdir()
    second = run(c.post("/api/projects", json={"name": "其他", "root_path": str(other_root)})).json()
    payload = {"type": "project", "kind": "task", "scope": "project", "value": {"title": "任务"}}
    first_id = review.enqueue(app.state.conn, None, first["id"], payload, [], "人工审核")
    other_id = review.enqueue(app.state.conn, None, second["id"], payload, [], "人工审核")
    personal_id = review.enqueue(app.state.conn, None, second["id"], {
        "type": "profile", "scope": "personal", "dimension": "goal", "text": "我的目标",
    }, [], "人工审核")
    scope = {"scope": "project", "project_id": first["id"]}
    listing = run(c.get("/api/review", params=scope)).json()
    assert listing["pending"] == 1 and [item["id"] for item in listing["items"]] == [first_id]
    assert run(c.get("/api/review", params={"scope": "personal"})).json()["items"][0]["id"] == personal_id
    assert run(c.get(f"/api/review/{other_id}", params=scope)).status_code == 404
    assert run(c.post(f"/api/review/{other_id}/decide", params=scope, json={"action": "approve"})).status_code == 404
    endpoint = f"/api/review/{first_id}/decide"
    body = {"action": "edit", "edits": {"scope": "personal", "value": {"title": "更新任务"}}}
    assert run(c.post(endpoint, params=scope, json=body)).json()["status"] == "edited"
    assert run(c.get(f"/api/review/{first_id}", params=scope)).json()["status"] == "edited"
    assert run(c.post(endpoint, params=scope, json=body)).status_code == 409
    assert run(c.get("/api/review", params=scope)).json()["pending"] == 0
    run(c.aclose())


def test_skip_turn_memory_also_skips_historical_analysis(env):
    from backend.analysis import _target_messages

    app, _, p_root, _ = env
    c, project, thread = setup(env)
    endpoint = f"/api/threads/{thread['id']}/messages"
    payload = {"request_id": rid(), "content": "仅本轮问答", "skip_memory": True}
    result = run(c.post(endpoint, json=payload))
    assert result.status_code == 200, result.json()
    ev = result.json()["event"]
    assert ev["skip_memory"] and ev["status"] == "noop"
    assert run(c.post(endpoint, json=payload)).json()["replayed"]
    assert run(c.post(endpoint, json={**payload, "skip_memory": False})).status_code == 409
    assert run(c.post(f"/api/events/{ev['id']}/retry-extraction")).status_code == 409
    assert not _target_messages(app.state.conn, "all", None)
    assert not _target_messages(app.state.conn, "project", project["id"])
    assert run(c.get(endpoint)).json()["messages"][0]["content"] == "仅本轮问答"
    run(c.aclose())


def test_profile_patch_conflict_and_archive(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    fake.push({"profile_claims": [{"dimension": "goal", "claim_key": "ship",
                                   "text": "本月发布 V2", "evidence": "本月发布 V2"}]})
    send(c, t["id"], "本月发布 V2")
    claim = run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"][0]
    ok = run(c.patch(f"/api/profile/{claim['id']}",
                     json={"expected_version": 1, "text": "本月发布 V2.1"}))
    assert ok.json()["status"] == "applied"
    stale = run(c.patch(f"/api/profile/{claim['id']}",
                        json={"expected_version": 1, "text": "过期"}))
    assert stale.json()["status"] == "conflict"
    assert stale.json()["current_version"] == 2
    arch = run(c.patch(f"/api/profile/{claim['id']}",
                       json={"expected_version": 2, "archive": True}))
    assert arch.json()["status"] == "applied"
    assert run(c.get(f"/api/profile?project_id={p['id']}")).json()["claims"] == []
    run(c.aclose())


# ---------- providers / DPAPI ----------

def test_dpapi_roundtrip_and_masked_api(env):
    app, fake, root, tmp = env
    blob = dpapi_protect(b"sk-secret-1234567890abcd")
    assert b"sk-secret" not in blob
    assert dpapi_unprotect(blob) == b"sk-secret-1234567890abcd"
    c, p, t = setup(env)
    r = run(c.post("/api/providers", json={
        "id": "deepseek", "name": "DeepSeek", "template": "deepseek",
        "base_url": "https://api.deepseek.com/v1", "api_key": "sk-secret-1234567890abcd",
        "models": [{"id": "deepseek-chat"}]}))
    assert r.status_code == 201
    raw = (tmp / "data" / "providers.json").read_text(encoding="utf-8")
    assert "sk-secret" not in raw  # 落盘密文
    lst = run(c.get("/api/providers")).json()
    prov = lst["providers"][0]
    assert prov["key_masked"] == "sk-****abcd" and "key_enc" not in prov
    assert lst["active"]["model_id"] == "deepseek-chat"
    cat = run(c.get("/api/models/catalog")).json()["models"]
    assert any(m["id"] == "deepseek-reasoner" for m in cat)  # 厂商已知模型入目录
    run(c.put("/api/models/active", json={"provider_id": "deepseek",
                                          "model_id": "deepseek-reasoner"}))
    run(c.put("/api/models/roles", json={"role": "judge", "provider_id": "deepseek",
                                         "model_id": "deepseek-chat"}))
    st = run(c.get("/api/model/status")).json()
    assert st["active"]["model_id"] == "deepseek-reasoner"
    assert st["roles"]["judge"]["model_id"] == "deepseek-chat"
    chk = run(c.post("/api/providers/deepseek/test", json={}))
    assert chk.json()["ok"] is True
    run(c.aclose())


def test_provider_validation_and_import_env(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    bad = run(c.post("/api/providers", json={
        "id": "Bad ID", "name": "x", "base_url": "https://a.b/v1",
        "api_key": "k", "models": [{"id": "m"}]}))
    assert bad.status_code == 400
    bad2 = run(c.post("/api/providers", json={
        "id": "ok", "name": "x", "base_url": "https://a.b/v1?x=1",
        "api_key": "k", "models": [{"id": "m"}]}))
    assert bad2.status_code == 400
    bad3 = run(c.post("/api/providers", json={
        "id": "ok", "name": "x", "base_url": "https://a.b/v1",
        "api_key": "k", "models": [{"id": "m", "context_window": 10}]}))
    assert bad3.status_code == 400
    import os
    old = {k: os.environ.get(k) for k in
           ("PERSONAL_AGENT_BASE_URL", "PERSONAL_AGENT_API_KEY", "PERSONAL_AGENT_MODEL")}
    os.environ.update({"PERSONAL_AGENT_BASE_URL": "https://env.example/v1",
                       "PERSONAL_AGENT_API_KEY": "sk-env-1234567890abcd",
                       "PERSONAL_AGENT_MODEL": "env-model"})
    try:
        r = run(c.post("/api/providers/import-env"))
        assert r.json()["imported"] is True
        assert run(c.get("/api/providers")).json()["providers"][0]["id"] == "env-import"
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    run(c.aclose())


# ---------- 计量 ----------

def test_usage_record_summary_prices(env):
    app, fake, root, tmp = env
    conn = app.state.conn
    m = app.state.metering
    m.record(role="reply", provider_id="p1", model="m1",
             usage={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                    "cached_tokens": 40}, seconds=1.5, thread_id=999)
    m.record(role="judge", provider_id="p1", model="m1",
             usage={"input_tokens": 200, "output_tokens": 30, "total_tokens": 230},
             seconds=0.8, thread_id=999)
    m.record(role="reply", provider_id="p1", model="m1", usage=None, seconds=0.1,
             thread_id=999, error_code="rate_limited")
    c, p, t = setup(env)
    s = run(c.get("/api/usage/summary?group=model")).json()["buckets"]
    assert s[0]["total"] == 350 and s[0]["cached"] == 40 and s[0]["calls"] == 3
    assert s[0]["cost"] is None  # 未配置单价不显示金额
    run(c.put("/api/usage/prices", json={"m1": {"input_per_m": 2, "output_per_m": 6}}))
    s2 = run(c.get("/api/usage/summary?group=model")).json()["buckets"]
    assert s2[0]["cost"] == pytest.approx((300 * 2 + 50 * 6) / 1_000_000)
    calls = run(c.get(f"/api/usage/calls?thread_id=999")).json()["calls"]
    assert len(calls) == 3
    assert calls[0]["usage_reported"] == 0  # 最新一条未报告
    st = run(c.get(f"/api/threads/{t['id']}/stats")).json()
    assert st["calls"] == 0  # 该会话无调用
    run(c.aclose())


def test_reply_failure_retry_in_place_single_bubble(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    from backend.errors import ServiceError
    request_id = rid()
    fake.push(ServiceError("auth_error", "拒绝", 502))
    r1 = send(c, t["id"], "建X", request_id=request_id)
    assert r1.json()["result"]["last_error"]["code"] == "auth_error"
    fake.push({"updates": [{"kind": "task", "item_key": "x", "value": {"title": "X"},
                            "evidence": "建X"}]})
    r2 = send(c, t["id"], "建X", request_id=request_id)
    assert r2.json()["assistant_message"] is not None
    msgs = run(c.get(f"/api/threads/{t['id']}/messages")).json()["messages"]
    assert sum(1 for m in msgs if m["role"] == "assistant") == 1  # 不追加重复气泡
    run(c.aclose())


def test_thread_title_first_user_message(env):
    app, fake, root, tmp = env
    c, p, t = setup(env)
    fake.push({"updates": []})
    send(c, t["id"], "第一条用户消息")
    fake.push({"updates": []})
    send(c, t["id"], "最后一条消息")
    threads = run(c.get(f"/api/projects/{p['id']}/threads")).json()["threads"]
    assert threads[0]["preview"] == "第一条用户消息"
    run(c.aclose())


# ---------- 迁移备份 ----------

def test_v1_migration_backup(tmp_path):
    path = tmp_path / "old" / "agent.db"
    path.parent.mkdir(parents=True)
    conn = db.connect(path)
    conn.executescript(db.SCHEMA)  # 仅 V1 结构
    conn.execute("INSERT INTO projects(name, root_path, created_at) VALUES('p','/x',1)")
    conn.close()
    db.init_db(path)
    backup = path.with_name(path.name + ".backup-v1")
    assert backup.exists() and backup.stat().st_size > 0
    conn = db.connect(path)
    assert conn.execute("SELECT value FROM app_meta WHERE key='storage_version'") \
        .fetchone()["value"] == "2"
    assert conn.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"] == 1
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='turns'").fetchone()
    conn.close()
