"""记忆服务：作用范围、当前值/历史版本、事务写入、重放、冲突、澄清与补答。

规则（见架构文档「跨会话写入与恢复」）：
- 接收与取证在同一事务记录用户消息与 pending 事件；
- 模型调用在事务之外；
- 提交在写事务内重新核对预期版本与来源事件顺序，结束旧版本、插入新版本、
  更新事件结果一次完成；新旧值一致给出 noop；
- 补答创建关联事件，成功后将原澄清事件标记 resolved；
- 同 request_id 同输入重放复用回执，不同输入返回冲突。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError

from .errors import ServiceError
from .schemas import (
    DecisionValue,
    FocusValue,
    ReportPreferenceValue,
    TaskValue,
)

VALUE_MODELS = {
    "task": TaskValue,
    "focus": FocusValue,
    "decision": DecisionValue,
    "report_preference": ReportPreferenceValue,
}
TERMINAL_STATUSES = {"done", "cancelled"}
FOCUS_ELIGIBLE_STATUSES = {"todo", "doing", "blocked"}


def now_ms() -> int:
    return int(time.time() * 1000)


def jdumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def jloads(text: str | None):
    return json.loads(text) if text else None


def normalize_root(path: str | Path) -> str:
    p = Path(path).resolve()
    s = str(p)
    if os.name == "nt":
        s = os.path.normcase(s)
    return s.rstrip("\\/") or s


def make_key(title: str) -> str:
    s = title.strip().lower()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"[^\w\-\u4e00-\u9fff]", "", s)
    return s or "item"


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


class _Conflict(Exception):
    def __init__(self, info: dict):
        super().__init__("version conflict")
        self.info = info


def _conflict_info(item: sqlite3.Row, cur: sqlite3.Row | None) -> dict:
    return {
        "item_id": item["id"],
        "kind": item["kind"],
        "item_key": item["item_key"],
        "current_version": cur["version"] if cur else 0,
        "current_value": jloads(cur["value_json"]) if cur else None,
        "is_archived": bool(cur["is_archived"]) if cur else False,
        "valid_from": cur["valid_from"] if cur else None,
    }


# ---------- 项目 / 会话 / 消息 ----------

def create_project(conn, name: str, root_path: str) -> dict:
    name = (name or "").strip()
    if not name:
        raise ServiceError("validation_error", "项目名称不能为空")
    p = Path(root_path)
    if not p.is_dir():
        raise ServiceError("invalid_directory", f"目录不存在或不可访问：{root_path}")
    norm = normalize_root(p)
    row = conn.execute("SELECT * FROM projects WHERE root_path=?", (norm,)).fetchone()
    if row and row["deleted_at"]:
        return restore_project(conn, row["id"], name, norm)
    if row:
        raise ServiceError("project_exists", "该目录已添加为项目，请打开已有项目", 409,
                           project=dict(row))
    cur = conn.execute(
        "INSERT INTO projects(name, root_path, created_at) VALUES(?,?,?)",
        (name, norm, now_ms()),
    )
    return dict(conn.execute("SELECT * FROM projects WHERE id=?", (cur.lastrowid,)).fetchone())


def list_projects(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM projects WHERE deleted_at IS NULL ORDER BY id")]


def get_project(conn, project_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM projects WHERE id=? AND deleted_at IS NULL",
        (project_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "项目不存在", 404)
    return dict(row)


def delete_project(conn, project_id: int) -> None:
    get_project(conn, project_id)
    busy = conn.execute(
        """SELECT COUNT(*) c FROM turns t JOIN threads th ON th.id=t.thread_id
           WHERE th.project_id=? AND t.status='judging'""", (project_id,)).fetchone()["c"]
    if busy:
        raise ServiceError("project_busy", "该项目有正在进行的回复或提取，请稍后再删除", 409)
    now = now_ms()
    with transaction(conn):
        conn.execute("UPDATE projects SET deleted_at=? WHERE id=?", (now, project_id))
        conn.execute(
            "UPDATE threads SET deleted_at=? WHERE project_id=? AND deleted_at IS NULL",
            (now, project_id))


def restore_project(conn, project_id: int, name: str, root_path: str) -> dict:
    with transaction(conn):
        conn.execute("UPDATE projects SET name=?, root_path=?, deleted_at=NULL WHERE id=?",
                     (name, root_path, project_id))
    return get_project(conn, project_id)


def create_thread(conn, project_id: int, reply_provider_id: str | None = None,
                  reply_model_id: str | None = None) -> dict:
    get_project(conn, project_id)
    cur = conn.execute(
        """INSERT INTO threads(project_id, created_at, reply_provider_id, reply_model_id)
           VALUES(?,?,?,?)""",
        (project_id, now_ms(), reply_provider_id, reply_model_id))
    return dict(conn.execute("SELECT * FROM threads WHERE id=?", (cur.lastrowid,)).fetchone())


def _thread_row(conn, thread_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "会话不存在", 404)
    return row


def get_thread(conn, thread_id: int) -> dict:
    row = _thread_row(conn, thread_id)
    if row["deleted_at"]:
        raise ServiceError("not_found", "会话已删除", 404, deleted=True)
    return dict(row)


def get_thread_any(conn, thread_id: int) -> dict:
    """包含已删除会话的原始行（历史来源展示用）。"""
    row = _thread_row(conn, thread_id)
    return {**dict(row), "deleted": bool(row["deleted_at"])}


def list_threads(conn, project_id: int) -> list[dict]:
    get_project(conn, project_id)
    rows = conn.execute(
        """SELECT t.*, (SELECT MAX(created_at) FROM messages m WHERE m.thread_id=t.id) AS last_message_at,
                  (SELECT content FROM messages m WHERE m.thread_id=t.id ORDER BY id ASC LIMIT 1) AS preview
           FROM threads t WHERE t.project_id=? AND t.deleted_at IS NULL ORDER BY t.id DESC""",
        (project_id,),
    )
    return [dict(r) for r in rows]


def set_thread_title(conn, thread_id: int, title: str | None) -> dict:
    get_thread(conn, thread_id)
    with transaction(conn):
        conn.execute("UPDATE threads SET title=? WHERE id=?",
                     ((title or "").strip()[:120] or None, thread_id))
    return dict(conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone())


def set_thread_model(conn, thread_id: int, provider_id: str | None,
                     model_id: str | None) -> dict:
    get_thread(conn, thread_id)
    with transaction(conn):
        conn.execute(
            "UPDATE threads SET reply_provider_id=?, reply_model_id=? WHERE id=?",
            (provider_id, model_id, thread_id))
    return dict(conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone())


def delete_thread(conn, thread_id: int) -> None:
    row = _thread_row(conn, thread_id)
    if row["deleted_at"]:
        return  # 重复删除幂等
    active = conn.execute(
        """SELECT COUNT(*) c FROM turns WHERE thread_id=? AND status='judging'
           AND (stop_reason IS NULL OR stop_reason='')""",
        (thread_id,)).fetchone()["c"]
    if active:
        raise ServiceError("thread_busy", "会话有正在进行的回复或提取，请完成后再删除", 409,
                           active_turns=active)
    with transaction(conn):
        conn.execute("UPDATE threads SET deleted_at=? WHERE id=?", (now_ms(), thread_id))


def add_message(conn, thread_id: int, role: str, content: str) -> dict:
    cur = conn.execute(
        "INSERT INTO messages(thread_id, role, content, created_at) VALUES(?,?,?,?)",
        (thread_id, role, content, now_ms()),
    )
    return dict(conn.execute("SELECT * FROM messages WHERE id=?", (cur.lastrowid,)).fetchone())


def list_messages(conn, thread_id: int) -> list[dict]:
    get_thread(conn, thread_id)
    return [dict(r) for r in conn.execute(
        "SELECT * FROM messages WHERE thread_id=? ORDER BY id", (thread_id,))]


def get_message(conn, message_id: int) -> dict:
    row = conn.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "消息不存在", 404)
    return dict(row)


def find_assistant_reply(conn, thread_id: int, message_id: int | None) -> dict | None:
    if message_id is None:
        return None
    row = conn.execute(
        "SELECT * FROM messages WHERE id=? AND thread_id=? AND role='assistant'",
        (message_id, thread_id),
    ).fetchone()
    return dict(row) if row else None


def get_message_source(conn, message_id: int) -> dict:
    m = get_message(conn, message_id)
    t = get_thread_any(conn, m["thread_id"])
    p = get_project(conn, t["project_id"])
    events = [dict(r) for r in conn.execute(
        "SELECT * FROM memory_events WHERE source_message_id=?", (message_id,))]
    return {"message": m, "thread": t, "project": p, "events": events}


# ---------- 事件 ----------

def get_event(conn, event_id: int) -> dict:
    row = conn.execute("SELECT * FROM memory_events WHERE id=?", (event_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "事件不存在", 404)
    return dict(row)


def find_event_by_request(conn, request_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM memory_events WHERE request_id=?", (request_id,)).fetchone()
    return dict(row) if row else None


def list_thread_events(conn, thread_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT e.* FROM memory_events e
           JOIN messages m ON m.id = e.source_message_id
           WHERE m.thread_id=? ORDER BY e.id""",
        (thread_id,),
    )
    return [dict(r) for r in rows]


def receive_chat(conn, thread_id: int, content: str, request_id: str,
                 reply_to_event_id: int | None = None, *, skip_memory: bool = False) -> dict:
    """同一事务记录用户消息与 pending 事件；处理重放与请求冲突。"""
    thread = get_thread(conn, thread_id)
    request = {"content": content, "thread_id": thread_id,
               "reply_to_event_id": reply_to_event_id}
    if skip_memory:
        request["skip_memory"] = True
        if reply_to_event_id is not None:
            raise ServiceError("validation_error", "记忆澄清需要允许写入记忆")
    with transaction(conn):
        ev = find_event_by_request(conn, request_id)
        if ev:
            if jloads(ev["request_json"]) != request:
                raise ServiceError("request_conflict", "同一请求标识对应不同输入", 409)
            return {"replayed": True, "event": ev, "message_id": ev["source_message_id"]}
        if reply_to_event_id is not None:
            orig = get_event(conn, reply_to_event_id)
            if orig["status"] != "needs_clarification":
                raise ServiceError("invalid_state", "原澄清事项已处理，无需补答", 409,
                                   event=orig)
            if orig["project_id"] != thread["project_id"]:
                raise ServiceError("scope_error", "补答只能关联当前项目的澄清事项")
        mid = conn.execute(
            "INSERT INTO messages(thread_id, role, content, created_at) VALUES(?,?,?,?)",
            (thread_id, "user", content, now_ms()),
        ).lastrowid
        eid = conn.execute(
            """INSERT INTO memory_events(request_id, project_id, source, source_message_id,
                   reply_to_event_id, status, request_json, created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (request_id, thread["project_id"], "chat", mid, reply_to_event_id,
             "pending", jdumps(request), now_ms()),
        ).lastrowid
        ev = get_event(conn, eid)
        return {"replayed": False, "event": ev, "message_id": mid}


# ---------- 记忆查询 ----------

def _item_row(conn, item_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM memory_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "记忆条目不存在", 404)
    return row


def current_version(conn, item_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM memory_versions WHERE item_id=? AND valid_to IS NULL", (item_id,)
    ).fetchone()


def version_at(conn, item_id: int, at: int) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT * FROM memory_versions WHERE item_id=? AND valid_from<=?
           AND (valid_to IS NULL OR valid_to>?) ORDER BY version DESC LIMIT 1""",
        (item_id, at, at),
    ).fetchone()


def find_item(conn, project_id: int | None, kind: str, item_key: str) -> sqlite3.Row | None:
    if project_id is None:
        return conn.execute(
            "SELECT * FROM memory_items WHERE project_id IS NULL AND kind=? AND item_key=?",
            (kind, item_key),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM memory_items WHERE project_id=? AND kind=? AND item_key=?",
        (project_id, kind, item_key),
    ).fetchone()


def _event_source(conn, ev: dict) -> dict:
    src = {
        "event_id": ev["id"],
        "source": ev["source"],
        "status": ev["status"],
        "created_at": ev["created_at"],
        "handled_at": ev["handled_at"],
        "source_message_id": ev["source_message_id"],
        "reply_to_event_id": ev["reply_to_event_id"],
    }
    if ev["source_message_id"]:
        m = get_message(conn, ev["source_message_id"])
        src["message"] = {"id": m["id"], "thread_id": m["thread_id"],
                          "content": m["content"], "created_at": m["created_at"]}
    if ev["reply_to_event_id"]:
        orig = get_event(conn, ev["reply_to_event_id"])
        orig_result = jloads(orig["result_json"]) or {}
        src["original_event_id"] = orig["id"]
        src["original_question"] = orig_result.get("clarification")
        if orig["source_message_id"]:
            om = get_message(conn, orig["source_message_id"])
            src["original_message"] = {"id": om["id"], "thread_id": om["thread_id"],
                                       "content": om["content"]}
    if ev["source"] == "panel":
        src["panel_request"] = jloads(ev["request_json"])
    return src


def _memory_view(conn, item: sqlite3.Row, v: sqlite3.Row) -> dict:
    ev = get_event(conn, v["event_id"])
    return {
        "id": item["id"],
        "project_id": item["project_id"],
        "kind": item["kind"],
        "item_key": item["item_key"],
        "version": v["version"],
        "value": jloads(v["value_json"]),
        "valid_from": v["valid_from"],
        "valid_to": v["valid_to"],
        "is_archived": bool(v["is_archived"]),
        "is_current": v["valid_to"] is None,
        "source": _event_source(conn, ev),
    }


def personal_preference(conn, at: int | None = None) -> dict | None:
    item = find_item(conn, None, "report_preference", "weekly")
    if not item:
        return None
    v = version_at(conn, item["id"], at) if at is not None else current_version(conn, item["id"])
    if v is None or v["is_archived"]:
        return None
    return _memory_view(conn, item, v)


def list_memories(conn, project_id: int, at: int | None = None,
                  include_archived: bool = False) -> dict:
    get_project(conn, project_id)
    items = []
    for it in conn.execute(
            "SELECT * FROM memory_items WHERE project_id=? ORDER BY kind, item_key",
            (project_id,)):
        v = version_at(conn, it["id"], at) if at is not None else current_version(conn, it["id"])
        if v is None:
            continue
        if v["is_archived"] and not include_archived:
            continue
        items.append(_memory_view(conn, it, v))
    personal = personal_preference(conn, at)
    project_pref = next((i for i in items if i["kind"] == "report_preference"), None)
    return {
        "items": items,
        "personal_report_preference": personal,
        "effective_report_preference": project_pref or personal,
        "at": at,
    }


def list_versions(conn, item_id: int) -> dict:
    item = _item_row(conn, item_id)
    versions = []
    for v in conn.execute(
            "SELECT * FROM memory_versions WHERE item_id=? ORDER BY version DESC", (item_id,)):
        ev = get_event(conn, v["event_id"])
        versions.append({
            "version": v["version"],
            "value": jloads(v["value_json"]),
            "valid_from": v["valid_from"],
            "valid_to": v["valid_to"],
            "is_archived": bool(v["is_archived"]),
            "is_current": v["valid_to"] is None,
            "source": _event_source(conn, ev),
        })
    return {"item": dict(item), "versions": versions}


# ---------- 值校验 ----------

def validate_value(kind: str, value: dict) -> dict:
    model = VALUE_MODELS.get(kind)
    if model is None:
        raise ServiceError("validation_error", f"未知记忆类型：{kind}")
    try:
        return model.model_validate(value).model_dump(mode="json")
    except ValidationError as e:
        raise ServiceError("validation_error", f"记忆值不合法：{e.errors(include_url=False)}")


def _check_focus_target(conn, project_id: int | None, task_id: int | None) -> None:
    if task_id is None:
        return
    row = conn.execute("SELECT * FROM memory_items WHERE id=?", (task_id,)).fetchone()
    if not row or row["kind"] != "task" or row["project_id"] != project_id:
        raise ServiceError("invalid_focus_target", "优先事项必须指向当前项目的任务",
                           task_id=task_id)
    v = current_version(conn, task_id)
    status = (jloads(v["value_json"]) or {}).get("status") if v else None
    if status not in FOCUS_ELIGIBLE_STATUSES:
        raise ServiceError("invalid_focus_target",
                           f"任务当前状态为 {status}，不能作为优先事项",
                           task_id=task_id, current_status=status)


# ---------- 事务提交 ----------

def _pending_commit(conn, event_id, project_id, turn_id):
    ev = get_event(conn, event_id)
    if ev["status"] != "pending":
        raise ServiceError("invalid_state", f"事件状态 {ev['status']} 不可提交", 409)
    turn = None
    if turn_id is not None:
        turn = conn.execute(
            """SELECT t.* FROM turns t JOIN messages u ON u.id=? AND u.thread_id=t.thread_id
               WHERE t.id=? AND t.event_id=? AND t.request_id=? AND t.status='judging'
                 AND u.role='user'""",
            (ev["source_message_id"], turn_id, event_id, ev["request_id"]),
        ).fetchone()
        if (turn is None or ev["source"] != "chat" or ev["project_id"] != project_id
                or not find_assistant_reply(conn, turn["thread_id"], turn["reply_message_id"])):
            raise ServiceError("invalid_state", "轮次与待提交的聊天事件不匹配", 409)
    return ev, turn


def _finish_event(conn, ev, turn, result, now):
    conn.execute(
        "UPDATE memory_events SET status=?, result_json=?, handled_at=? WHERE id=?",
        (result["status"], jdumps(result), now, ev["id"]),
    )
    if turn is not None:
        conn.execute("UPDATE turns SET status='judged', updated_at=? WHERE id=?",
                     (now, turn["id"]))
    return result


def _resolve_target(conn, project_id: int | None, ch: dict, now: int) -> sqlite3.Row:
    scope = ch.get("scope", "project")
    if scope == "personal":
        if ch.get("kind") != "report_preference" and not ch.get("item_id"):
            raise ServiceError("scope_error", "只有周报偏好支持个人作用范围")
        pid = None
    else:
        pid = project_id
    if ch.get("item_id"):
        item = _item_row(conn, ch["item_id"])
        if item["project_id"] != pid:
            raise ServiceError("scope_error", "目标记忆不属于当前作用范围")
        if scope == "personal" and item["kind"] != "report_preference":
            raise ServiceError("scope_error", "只有周报偏好支持个人作用范围")
        return item
    kind = ch.get("kind")
    if not kind:
        raise ServiceError("validation_error", "缺少记忆类型")
    key = ch.get("item_key")
    if kind == "focus":
        key = "current"
    elif kind == "report_preference":
        key = "weekly"
    if not key:
        value = ch.get("value") or {}
        title = value.get("title") or value.get("text")
        if not title:
            raise ServiceError("validation_error", "新建记忆需要 item_key 或标题")
        key = make_key(title)
    item = find_item(conn, pid, kind, key)
    if item:
        return item
    cur = conn.execute(
        "INSERT INTO memory_items(project_id, kind, item_key, created_at) VALUES(?,?,?,?)",
        (pid, kind, key, now),
    )
    return _item_row(conn, cur.lastrowid)


def commit_changes(conn, event_id: int, project_id: int | None, changes: list[dict],
                   expected_versions: dict[int, int] | None = None,
                   reply_text: str = "", clarification: dict | None = None,
                   resolve_event_id: int | None = None, *, turn_id: int | None = None) -> dict:
    """在写事务内提交一批变更。

    changes 元素：{item_id?, kind?, item_key?, scope?, value?, archive?, evidence?}
    同一条目的多处修改按顺序合成一个新值。冲突时整批回滚，事件标记 conflict。
    """
    now = now_ms()
    applied: list[dict] = []
    noop: list[dict] = []
    try:
        with transaction(conn):
            ev, turn = _pending_commit(conn, event_id, project_id, turn_id)
            explicit_focus = False
            task_status_changes: dict[int, str] = {}
            for ch in changes:
                item = _resolve_target(conn, project_id, ch, now)
                cur = current_version(conn, item["id"])
                cur_ver = cur["version"] if cur else 0
                already_ours = cur is not None and cur["event_id"] == event_id
                if not already_ours:
                    if expected_versions and item["id"] in expected_versions:
                        if expected_versions[item["id"]] != cur_ver:
                            raise _Conflict(_conflict_info(item, cur))
                    if cur is not None and cur["event_id"] > event_id:
                        # 较早请求晚到：现行版本来自更晚的事件，拒绝覆盖
                        raise _Conflict(_conflict_info(item, cur))
                archive = bool(ch.get("archive"))
                if archive:
                    if cur is None:
                        raise ServiceError("not_found", "归档目标没有有效版本", 404)
                    new_value = jloads(cur["value_json"])
                    new_archived = True
                else:
                    base = jloads(cur["value_json"]) if cur else {}
                    incoming = dict(ch.get("value") or {})
                    # focus 允许用 task_key 引用同批新建的任务，在事务内解析为 task_id
                    if item["kind"] == "focus" and incoming.get("task_key"):
                        key = incoming.pop("task_key")
                        t = find_item(conn, project_id, "task", key)
                        if not t:
                            raise ServiceError("invalid_focus_target",
                                               f"找不到任务键 {key}", task_key=key)
                        incoming["task_id"] = t["id"]
                    new_value = validate_value(item["kind"], {**base, **incoming})
                    new_archived = bool(cur["is_archived"]) if cur else False
                    if item["kind"] == "focus":
                        explicit_focus = True
                        _check_focus_target(conn, item["project_id"], new_value["task_id"])
                    if item["kind"] == "task":
                        task_status_changes[item["id"]] = new_value["status"]
                if (cur is not None and jloads(cur["value_json"]) == new_value
                        and bool(cur["is_archived"]) == new_archived):
                    noop.append({"item_id": item["id"], "kind": item["kind"],
                                 "item_key": item["item_key"], "version": cur_ver})
                    continue
                if cur is not None:
                    conn.execute(
                        "UPDATE memory_versions SET valid_to=? WHERE item_id=? AND version=?",
                        (now, item["id"], cur_ver),
                    )
                conn.execute(
                    """INSERT INTO memory_versions(item_id, version, event_id, value_json,
                           valid_from, valid_to, is_archived) VALUES(?,?,?,?,?,NULL,?)""",
                    (item["id"], cur_ver + 1, event_id, jdumps(new_value), now,
                     int(new_archived)),
                )
                applied.append({
                    "item_id": item["id"], "kind": item["kind"], "item_key": item["item_key"],
                    "version": cur_ver + 1, "value": new_value,
                    "previous_value": jloads(cur["value_json"]) if cur else None,
                    "is_archived": new_archived,
                })
            # 完成/取消的任务若是当前优先事项：同次更新清空（除非本批显式设置了优先事项）
            if task_status_changes and not explicit_focus:
                fitem = find_item(conn, project_id, "focus", "current")
                if fitem:
                    fv = current_version(conn, fitem["id"])
                    if fv:
                        fval = jloads(fv["value_json"]) or {}
                        tid = fval.get("task_id")
                        if tid in task_status_changes and \
                                task_status_changes[tid] in TERMINAL_STATUSES:
                            if fv["event_id"] > event_id:
                                raise _Conflict(_conflict_info(fitem, fv))
                            conn.execute(
                                "UPDATE memory_versions SET valid_to=? WHERE item_id=? AND version=?",
                                (now, fitem["id"], fv["version"]),
                            )
                            new_fval = {**fval, "task_id": None}
                            conn.execute(
                                """INSERT INTO memory_versions(item_id, version, event_id, value_json,
                                       valid_from, valid_to, is_archived) VALUES(?,?,?,?,?,NULL,0)""",
                                (fitem["id"], fv["version"] + 1, event_id, jdumps(new_fval), now),
                            )
                            applied.append({
                                "item_id": fitem["id"], "kind": "focus", "item_key": "current",
                                "version": fv["version"] + 1, "value": new_fval,
                                "previous_value": fval, "is_archived": False,
                                "auto_cleared": True,
                            })
            if clarification:
                status = "needs_clarification"
            elif applied:
                status = "applied"
            else:
                status = "noop"
            result = {"status": status, "applied": applied, "noop": noop,
                      "clarification": clarification, "reply_text": reply_text}
            if turn is not None:
                result["assistant_message_id"] = turn["reply_message_id"]
                resolve_event_id = (ev["reply_to_event_id"]
                                    if not clarification and (applied or noop) else None)
            if resolve_event_id:
                orig = get_event(conn, resolve_event_id)
                if orig["status"] == "needs_clarification" and orig["project_id"] == project_id:
                    ores = jloads(orig["result_json"]) or {}
                    ores["resolved_by_event_id"] = event_id
                    conn.execute(
                        "UPDATE memory_events SET status='resolved', result_json=?, handled_at=? WHERE id=?",
                        (jdumps(ores), now, resolve_event_id),
                    )
                    result["resolved_event_id"] = resolve_event_id
            return _finish_event(conn, ev, turn, result, now)
    except _Conflict as c:
        result = {
            "status": "conflict", "applied": [], "noop": [], "clarification": None,
            "conflict": c.info,
            "reply_text": "这条记忆已更新，请查看最新内容后重新提交。",
        }
        with transaction(conn):
            ev, turn = _pending_commit(conn, event_id, project_id, turn_id)
            if turn is not None:
                result["assistant_message_id"] = turn["reply_message_id"]
            return _finish_event(conn, ev, turn, result, now_ms())


_CHAT_ERROR_MESSAGES = {
    "auth_error": "模型服务拒绝了认证或访问请求，请检查密钥与模型权限。",
    "config_missing": "模型配置还未就绪，请检查服务设置。",
    "crypto_error": "无法读取模型凭据，请在服务设置里更新密钥。",
    "interrupted": "应用中断，请重试。",
    "invalid_focus_target": "提取的优先事项已不可用，请查看项目任务。",
    "invalid_state": "聊天事件状态已变化，请刷新后重试。",
    "model_unavailable": "模型服务不可用，请检查模型配置与连接。",
    "not_found": "处理本轮所需的记录已不存在，请刷新后重试。",
    "rate_limited": "模型服务限流，请稍后重试。",
    "scope_error": "提取的记忆超出当前作用范围。",
    "timeout": "模型服务响应超时，请稍后重试。",
    "validation_error": "提取的记忆字段无法校验，请重试。",
}


def _write_turn_failure(conn, turn, result_json, has_reply, exc):
    code = exc.code if isinstance(exc, ServiceError) else "invalid_output"
    if code not in _CHAT_ERROR_MESSAGES:
        code = "invalid_output"
    fallback = "记忆提取结果无法处理，请重试。" if has_reply else "模型未能生成回复，请重试。"
    retryable = code in ("invalid_output", "interrupted", "rate_limited", "timeout", "model_unavailable")
    if isinstance(exc, ServiceError):
        retryable = bool(exc.payload.get("retryable", retryable))
    error = {"stage": "extraction" if has_reply else "reply", "code": code,
             "message": _CHAT_ERROR_MESSAGES.get(code, fallback), "retryable": retryable}
    result = jloads(result_json) or {}
    result["last_error"] = error
    conn.execute("UPDATE memory_events SET result_json=? WHERE id=? AND status='pending'",
                 (jdumps(result), turn["event_id"]))
    conn.execute("UPDATE turns SET status='failed', updated_at=? WHERE id=?",
                 (now_ms(), turn["id"]))
    return error


def fail_chat_turn(conn, turn_id: int, exc: BaseException) -> dict | None:
    """事务内记录失败阶段。用已持久化的回复确定可重试的操作。"""
    with transaction(conn):
        turn = conn.execute(
            """SELECT t.*, e.result_json FROM turns t JOIN memory_events e ON e.id=t.event_id
               AND e.request_id=t.request_id AND e.source='chat'
               WHERE t.id=? AND t.status IN ('judging', 'replied') AND e.status='pending'""",
            (turn_id,),
        ).fetchone()
        if not turn:
            return None
        am = find_assistant_reply(conn, turn["thread_id"], turn["reply_message_id"])
        return _write_turn_failure(conn, turn, turn["result_json"], am is not None, exc)


def recover_chat_turns(conn) -> None:
    """修复旧提取回执，并恢复上次退出时仍在处理的轮次。"""
    with transaction(conn):
        rows = conn.execute(
            """SELECT t.*, e.status AS event_status, e.result_json,
                      a.id AS assistant_id, a.content AS reply_text
               FROM turns t
               JOIN threads th ON th.id=t.thread_id
               JOIN memory_events e ON e.id=t.event_id AND e.request_id=t.request_id
                   AND e.source='chat' AND e.project_id=th.project_id
               JOIN messages u ON u.id=e.source_message_id AND u.thread_id=t.thread_id AND u.role='user'
               LEFT JOIN messages a ON a.id=t.reply_message_id AND a.thread_id=t.thread_id AND a.role='assistant'
               WHERE t.status IN ('replied', 'judging')
                  OR (a.id IS NOT NULL AND t.status='judged' AND e.status='pending')
                  OR (a.id IS NOT NULL AND t.status='failed' AND e.status<>'pending')""",
        ).fetchall()
        for turn in rows:
            if turn["event_status"] != "pending":
                if turn["assistant_id"] is not None:
                    conn.execute("UPDATE turns SET status='judged' WHERE id=?", (turn["id"],))
            elif turn["status"] == "judged":
                result = {"status": "noop", "applied": [], "noop": [], "clarification": None,
                          "reply_text": turn["reply_text"], "assistant_message_id": turn["assistant_id"]}
                conn.execute(
                    """UPDATE memory_events SET status='noop', result_json=?,
                           handled_at=COALESCE(handled_at, ?) WHERE id=? AND status='pending'""",
                    (jdumps(result), turn["updated_at"], turn["event_id"]),
                )
            else:
                _write_turn_failure(conn, turn, turn["result_json"], turn["assistant_id"] is not None,
                                    ServiceError("interrupted", ""))


# ---------- 手动编辑 / 归档 ----------

def manual_edit(conn, item_id: int, request_id: str, expected_version: int,
                value: dict | None = None, archive: bool = False) -> dict:
    item = _item_row(conn, item_id)
    request = {"item_id": item_id, "expected_version": expected_version,
               "value": value, "archive": archive}
    with transaction(conn):
        ev = find_event_by_request(conn, request_id)
        if ev:
            if jloads(ev["request_json"]) != request:
                raise ServiceError("request_conflict", "同一请求标识对应不同输入", 409)
            if ev["status"] != "pending":
                return {"replayed": True, "event_id": ev["id"],
                        "result": jloads(ev["result_json"])}
            event_id = ev["id"]
        else:
            event_id = conn.execute(
                """INSERT INTO memory_events(request_id, project_id, source, status,
                       request_json, created_at) VALUES(?,?,?,?,?,?)""",
                (request_id, item["project_id"], "panel", "pending",
                 jdumps(request), now_ms()),
            ).lastrowid
    ch: dict = {"item_id": item_id, "archive": archive}
    if value is not None:
        ch["value"] = value
    result = commit_changes(
        conn, event_id, item["project_id"], [ch],
        expected_versions={item_id: expected_version},
        reply_text="已归档该记忆。" if archive else "已保存修改。",
    )
    return {"replayed": False, "event_id": event_id, "result": result}
