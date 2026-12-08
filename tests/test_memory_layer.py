"""阶段一验收：记忆数据层。关联 AC-01 / AC-03 / AC-06 的数据部分。"""
from __future__ import annotations

import sqlite3
import time
import uuid

import pytest

from backend import db, memory_service as ms
from backend.errors import ServiceError
from conftest import chat_update, rid


# ---------- 初始化与约束 ----------

def test_schema_unique_constraints(conn, project):
    t = ms.create_thread(conn, project["id"])
    r1 = rid()
    ms.receive_chat(conn, t["id"], "第一条", r1)
    with pytest.raises(ServiceError) as e:
        ms.receive_chat(conn, t["id"], "不同内容", r1)
    assert e.value.code == "request_conflict"
    # 规范化目录唯一
    with pytest.raises(ServiceError) as e2:
        ms.create_project(conn, "重复", project["root_path"])
    assert e2.value.code == "project_exists"


def test_one_current_version_partial_index(conn, project):
    t = ms.create_thread(conn, project["id"])
    recv = ms.receive_chat(conn, t["id"], "建任务", rid())
    eid = recv["event"]["id"]
    ms.commit_changes(conn, eid, project["id"], [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "todo"}}])
    item = ms.find_item(conn, project["id"], "task", "login")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """INSERT INTO memory_versions(item_id, version, event_id, value_json,
                   valid_from, valid_to, is_archived) VALUES(?,?,?,?,?,NULL,0)""",
            (item["id"], 99, eid, "{}", ms.now_ms()))


def test_personal_item_unique(conn):
    t_proj = None
    # 个人偏好条目：project_id 为空，(kind,item_key) 部分唯一索引
    conn.execute(
        "INSERT INTO memory_items(project_id, kind, item_key, created_at) VALUES(NULL,'report_preference','weekly',?)",
        (ms.now_ms(),))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO memory_items(project_id, kind, item_key, created_at) VALUES(NULL,'report_preference','weekly',?)",
            (ms.now_ms(),))


# ---------- 跨会话写入与恢复（AC-01） ----------

def test_cross_session_decision_correction_reopen(db_path, conn, project):
    a = ms.create_thread(conn, project["id"])
    b = ms.create_thread(conn, project["id"])
    ra = chat_update(conn, a, "导出格式确定为 CSV。", [
        {"kind": "decision", "item_key": "export-format",
         "value": {"text": "导出格式为 CSV"}}])
    assert ra["result"]["status"] == "applied"
    rb = chat_update(conn, b, "更正：导出格式改为 PDF。", [
        {"kind": "decision", "item_key": "export-format",
         "value": {"text": "导出格式为 PDF", "reason": "需要排版"}}])
    assert rb["result"]["status"] == "applied"
    item = ms.find_item(conn, project["id"], "decision", "export-format")
    assert ms.current_version(conn, item["id"])["version"] == 2
    conn.close()

    # 关闭并重新打开数据库，会话 C 读到最新值与来源
    c2 = db.connect(db_path)
    try:
        c = ms.create_thread(c2, project["id"])
        mem = ms.list_memories(c2, project["id"])
        decisions = [i for i in mem["items"] if i["kind"] == "decision"]
        assert len(decisions) == 1
        d = decisions[0]
        assert d["value"]["text"] == "导出格式为 PDF"
        assert d["version"] == 2
        assert d["source"]["message"]["content"] == "更正：导出格式改为 PDF。"
        assert d["source"]["message"]["thread_id"] == b["id"]
        hist = ms.list_versions(c2, item["id"])
        assert [v["version"] for v in hist["versions"]] == [2, 1]
        assert hist["versions"][1]["value"]["text"] == "导出格式为 CSV"
        assert hist["versions"][1]["source"]["message"]["thread_id"] == a["id"]
        assert hist["versions"][0]["is_current"] is True
        assert hist["versions"][1]["is_current"] is False
    finally:
        c2.close()


def test_history_query_at_time(conn, project):
    t = ms.create_thread(conn, project["id"])
    r1 = chat_update(conn, t, "先做登录", [
        {"kind": "decision", "item_key": "order", "value": {"text": "先做登录"}}])
    time.sleep(0.005)  # 确保两次写入不在同一毫秒，历史时点可区分
    t1 = ms.now_ms()
    time.sleep(0.005)
    chat_update(conn, t, "改为先做导出", [
        {"kind": "decision", "item_key": "order", "value": {"text": "先做导出"}}])
    item = ms.find_item(conn, project["id"], "decision", "order")
    old = ms.version_at(conn, item["id"], t1)
    assert ms.jloads(old["value_json"])["text"] == "先做登录"
    mem_old = ms.list_memories(conn, project["id"], at=t1)
    assert [i["value"]["text"] for i in mem_old["items"] if i["kind"] == "decision"] == ["先做登录"]
    mem_now = ms.list_memories(conn, project["id"])
    assert [i["value"]["text"] for i in mem_now["items"] if i["kind"] == "decision"] == ["先做导出"]


# ---------- 项目隔离（AC-06） ----------

def test_project_isolation_same_task_name(conn, project, project2):
    ta = ms.create_thread(conn, project["id"])
    tb = ms.create_thread(conn, project["id"])
    chat_update(conn, ta, "登录完成了", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"}}])
    chat_update(conn, tb, "登录完成了", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "done"}}])
    # 项目B同名任务独立
    tc = ms.create_thread(conn, project2["id"])
    chat_update(conn, tc, "登录还在做", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"}}])
    ia = ms.find_item(conn, project["id"], "task", "login")
    ib = ms.find_item(conn, project2["id"], "task", "login")
    assert ia["id"] != ib["id"]
    assert ms.jloads(ms.current_version(conn, ia["id"])["value_json"])["status"] == "done"
    assert ms.jloads(ms.current_version(conn, ib["id"])["value_json"])["status"] == "doing"
    # 跨项目引用被拒绝：整批回滚，事件保留 pending
    t2 = ms.create_thread(conn, project2["id"])
    recv = ms.receive_chat(conn, t2["id"], "把A的任务设为优先", rid())
    with pytest.raises(ServiceError) as e:
        ms.commit_changes(conn, recv["event"]["id"], project2["id"], [
            {"kind": "focus", "value": {"task_id": ia["id"]}}])
    assert e.value.code == "invalid_focus_target"
    assert ms.find_item(conn, project2["id"], "focus", "current") is None
    assert ms.get_event(conn, recv["event"]["id"])["status"] == "pending"


# ---------- 重放与冲突（AC-03） ----------

def test_manual_edit_replay_and_conflict(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "导出格式确定为 CSV", [
        {"kind": "decision", "item_key": "fmt", "value": {"text": "导出格式为 CSV"}}])
    item = ms.find_item(conn, project["id"], "decision", "fmt")
    v1 = ms.current_version(conn, item["id"])["version"]

    request_id = rid()
    ok = ms.manual_edit(conn, item["id"], request_id, v1,
                        value={"text": "导出格式为 CSV", "reason": "表格分析"})
    assert ok["result"]["status"] == "applied"
    v2 = ok["result"]["applied"][0]["version"]

    # 重复提交：同一结果，不新增版本
    again = ms.manual_edit(conn, item["id"], request_id, v1,
                           value={"text": "导出格式为 CSV", "reason": "表格分析"})
    assert again["replayed"] is True
    assert again["result"] == ok["result"]
    assert len(ms.list_versions(conn, item["id"])["versions"]) == 2

    # 旧版本提交：冲突并返回最新值；历史里只有实际生效版本
    stale = ms.manual_edit(conn, item["id"], rid(), v1, value={"text": "过期修改"})
    assert stale["result"]["status"] == "conflict"
    assert stale["result"]["conflict"]["current_version"] == v2
    assert stale["result"]["conflict"]["current_value"]["reason"] == "表格分析"
    versions = ms.list_versions(conn, item["id"])["versions"]
    assert [v["version"] for v in versions] == [2, 1]
    assert all(v["value"]["text"] != "过期修改" for v in versions)

    # 同一 request_id 不同输入：请求冲突
    with pytest.raises(ServiceError) as e:
        ms.manual_edit(conn, item["id"], request_id, v1, value={"text": "别的"})
    assert e.value.code == "request_conflict"


def test_stale_event_cannot_overwrite_newer(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "建任务", [
        {"kind": "task", "item_key": "x", "value": {"title": "任务X", "status": "todo"}}])
    item = ms.find_item(conn, project["id"], "task", "x")
    # 较早的 pending 事件
    early = ms.receive_chat(conn, t["id"], "较早请求", rid())
    # 较晚事件先提交
    late = ms.receive_chat(conn, t["id"], "较晚请求", rid())
    ms.commit_changes(conn, late["event"]["id"], project["id"], [
        {"item_id": item["id"], "value": {"status": "doing"}}])
    # 较早请求晚到：冲突，不覆盖
    res = ms.commit_changes(conn, early["event"]["id"], project["id"], [
        {"item_id": item["id"], "value": {"status": "blocked"}}])
    assert res["status"] == "conflict"
    assert ms.jloads(ms.current_version(conn, item["id"])["value_json"])["status"] == "doing"


def test_noop_when_value_unchanged(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "建任务", [
        {"kind": "task", "item_key": "x", "value": {"title": "任务X", "status": "todo"}}])
    item = ms.find_item(conn, project["id"], "task", "x")
    res = chat_update(conn, t, "任务X还是待办", [
        {"item_id": item["id"], "value": {"status": "todo"}}])
    assert res["result"]["status"] == "noop"
    assert len(ms.list_versions(conn, item["id"])["versions"]) == 1


# ---------- 归档 ----------

def test_archive_traceable_and_filtered(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "记录决定", [
        {"kind": "decision", "item_key": "d", "value": {"text": "旧决定"}}])
    item = ms.find_item(conn, project["id"], "decision", "d")
    v = ms.current_version(conn, item["id"])["version"]
    res = ms.manual_edit(conn, item["id"], rid(), v, archive=True)
    assert res["result"]["status"] == "applied"
    assert res["result"]["applied"][0]["is_archived"] is True
    mem = ms.list_memories(conn, project["id"])
    assert all(i["id"] != item["id"] for i in mem["items"])
    mem_all = ms.list_memories(conn, project["id"], include_archived=True)
    assert any(i["id"] == item["id"] and i["is_archived"] for i in mem_all["items"])
    hist = ms.list_versions(conn, item["id"])
    assert hist["versions"][0]["source"]["source"] == "panel"


# ---------- 优先事项联动 ----------

def test_focus_auto_clear_on_done(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "先做登录", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"}},
    ])
    login = ms.find_item(conn, project["id"], "task", "login")
    chat_update(conn, t, "优先登录", [
        {"kind": "focus", "value": {"task_id": login["id"]}}])
    res = chat_update(conn, t, "登录完成了", [
        {"item_id": login["id"], "value": {"status": "done"}}])
    assert res["result"]["status"] == "applied"
    focus = ms.find_item(conn, project["id"], "focus", "current")
    assert ms.jloads(ms.current_version(conn, focus["id"])["value_json"])["task_id"] is None
    cleared = [a for a in res["result"]["applied"] if a.get("auto_cleared")]
    assert cleared and cleared[0]["kind"] == "focus"


def test_focus_switch_to_explicit_new_task(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "登录中", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"}}])
    login = ms.find_item(conn, project["id"], "task", "login")
    chat_update(conn, t, "优先登录", [{"kind": "focus", "value": {"task_id": login["id"]}}])
    res = chat_update(conn, t, "登录完成了，接下来做 CSV 导出", [
        {"item_id": login["id"], "value": {"status": "done"}},
        {"kind": "task", "item_key": "csv-export", "value": {"title": "CSV 导出", "status": "todo"}},
    ])
    csv = ms.find_item(conn, project["id"], "task", "csv-export")
    res2 = chat_update(conn, t, "优先 CSV 导出", [
        {"kind": "focus", "value": {"task_id": csv["id"]}}])
    focus = ms.find_item(conn, project["id"], "focus", "current")
    assert ms.jloads(ms.current_version(conn, focus["id"])["value_json"])["task_id"] == csv["id"]


def test_focus_rejects_done_task(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "完成登录", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "done"}}])
    login = ms.find_item(conn, project["id"], "task", "login")
    recv = ms.receive_chat(conn, t["id"], "优先登录", rid())
    with pytest.raises(ServiceError) as e:
        ms.commit_changes(conn, recv["event"]["id"], project["id"], [
            {"kind": "focus", "value": {"task_id": login["id"]}}])
    assert e.value.code == "invalid_focus_target"


# ---------- 失败注入：完整回滚 ----------

class FaultyConn:
    """在第二次插入版本时注入故障，验证旧版本结束后能完整回滚。"""

    def __init__(self, real):
        self._real = real
        self._inserts = 0

    def execute(self, sql, params=()):
        if "INSERT INTO memory_versions" in sql:
            self._inserts += 1
            if self._inserts == 2:
                raise sqlite3.OperationalError("injected failure")
        return self._real.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_rollback_on_failure_injection(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "两个任务", [
        {"kind": "task", "item_key": "a", "value": {"title": "A", "status": "todo"}},
        {"kind": "task", "item_key": "b", "value": {"title": "B", "status": "todo"}},
    ])
    ia = ms.find_item(conn, project["id"], "task", "a")
    ib = ms.find_item(conn, project["id"], "task", "b")
    recv = ms.receive_chat(conn, t["id"], "都开始做", rid())
    faulty = FaultyConn(conn)
    with pytest.raises(sqlite3.OperationalError):
        ms.commit_changes(faulty, recv["event"]["id"], project["id"], [
            {"item_id": ia["id"], "value": {"status": "doing"}},
            {"item_id": ib["id"], "value": {"status": "doing"}},
        ])
    # 两条旧版本仍是当前版本，没有残留新版本；事件仍 pending 可重试
    assert ms.current_version(conn, ia["id"])["version"] == 1
    assert ms.current_version(conn, ib["id"])["version"] == 1
    assert ms.get_event(conn, recv["event"]["id"])["status"] == "pending"
    # 沿用请求标识重试成功
    res = ms.commit_changes(conn, recv["event"]["id"], project["id"], [
        {"item_id": ia["id"], "value": {"status": "doing"}},
        {"item_id": ib["id"], "value": {"status": "doing"}},
    ])
    assert res["status"] == "applied"


# ---------- 个人周报偏好 ----------

def test_personal_preference_default_and_override(conn, project):
    t = ms.create_thread(conn, project["id"])
    chat_update(conn, t, "所有项目周报按完成、阻塞、下一步写", [
        {"kind": "report_preference", "scope": "personal",
         "value": {"sections": ["已完成", "阻塞", "下一步"]}}])
    mem = ms.list_memories(conn, project["id"])
    assert mem["effective_report_preference"]["value"]["sections"] == ["已完成", "阻塞", "下一步"]
    assert mem["effective_report_preference"]["project_id"] is None
    chat_update(conn, t, "这个项目周报加一栏风险", [
        {"kind": "report_preference",
         "value": {"sections": ["已完成", "阻塞", "下一步", "风险"]}}])
    mem2 = ms.list_memories(conn, project["id"])
    assert mem2["effective_report_preference"]["project_id"] == project["id"]
    assert mem2["effective_report_preference"]["value"]["sections"][-1] == "风险"
    # 个人作用范围只允许周报偏好
    recv = ms.receive_chat(conn, t["id"], "个人任务", rid())
    with pytest.raises(ServiceError):
        ms.commit_changes(conn, recv["event"]["id"], project["id"], [
            {"kind": "task", "scope": "personal", "item_key": "p", "value": {"title": "P"}}])
