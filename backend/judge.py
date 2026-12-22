"""后台 judge：轮次回复落库后异步提取记忆/画像/澄清；路由自动写入或待审。

judge 失败不影响已落库回复；turn.status=failed 保留「重试提取」入口。
"""
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from . import memory_service as ms
from . import profile, review
from .errors import ServiceError
from .schemas import JudgeOutput

JUDGE_SYSTEM = """你是安妮 ANNIE 的记忆 judge。阅读本轮用户消息与项目记忆/画像上下文，只输出 JSON：
{"updates": [...], "clarifications": [...], "profile_claims": [...], "reply_notes": "可选补充说明"}

updates 元素：{"kind": task|focus|decision|report_preference, "item_id" 或 "item_key",
 "value": 字段, "evidence": 用户原话连续片段, "scope": project|personal,
 "confidence": high|medium|low, "sensitive": bool}
profile_claims 元素：{"dimension": preference|habit|goal|fact|experience, "claim_key", "text",
 "value" 可选, "aliases" 可选, "evidence": 原话片段, "confidence", "sensitive", "scope"}
clarifications 元素：{"question", "options": [{"item_id","label"}], "kind"}

规则：
1. 只提取用户明确表达的内容；临时设想不提取。evidence 必须逐字出自用户消息。
2. 有把握且非敏感 → confidence=high, sensitive=false；含糊、推测、涉及隐私/凭据/健康/财务等 → 降低 confidence 或 sensitive=true。
3. 对象歧义时输出 clarifications（具体问题＋已知候选），可独立确认的 updates 照常输出。
4. 完成/取消优先事项不要自行清空 focus（系统处理）；用户明确指定新优先事项时输出 focus 更新。
5. 画像 claim 描述用户偏好/习惯/目标/事实/经历，跨会话稳定；项目内事实可用 scope=project。
6. 没有可提取内容时输出空数组。不要编造记忆中没有的候选 item_id。"""


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


async def run_judge(app, turn_id: int) -> None:
    conn = app.state.conn
    bus = app.state.bus
    row = conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
    if not row or row["status"] not in ("replied", "judging"):
        return
    turn = dict(row)
    thread = ms.get_thread(conn, turn["thread_id"])
    project_id = thread["project_id"]
    key = f"thread-{thread['id']}"
    if not turn["event_id"] or not ms.find_assistant_reply(conn, thread["id"], turn["reply_message_id"]):
        return
    event = ms.get_event(conn, turn["event_id"])
    if event["status"] != "pending" or event["source"] != "chat" or event["request_id"] != turn["request_id"]:
        return
    msg = ms.get_message(conn, event["source_message_id"])
    if msg["thread_id"] != thread["id"] or msg["role"] != "user":
        raise ServiceError("invalid_state", "记忆事件的来源消息与轮次不匹配", 409)
    content, message_id = msg["content"], msg["id"]
    conn.execute("UPDATE turns SET status='judging', updated_at=? WHERE id=?",
                 (ms.now_ms(), turn_id))
    bus.publish(key, {"type": "judging", "turn_id": turn_id})
    settings = app.state.store.data
    review_mode = settings.get("review_mode", "auto")
    client = app.state.registry.client_for("judge")
    mem = ms.list_memories(conn, project_id)
    injected = profile.search(conn, content, project_id)
    reply_context = None
    if event["reply_to_event_id"]:
        orig = ms.get_event(conn, event["reply_to_event_id"])
        ores = ms.jloads(orig["result_json"]) or {}
        reply_context = {"original_event_id": orig["id"],
                         "question": ores.get("clarification")}
        if orig["source_message_id"]:
            om = ms.get_message(conn, orig["source_message_id"])
            reply_context["original_user_message"] = om["content"]
    payload = {"user_message": content, "current_memories": mem["items"],
               "profile_injected": injected, "reply_context": reply_context}
    for attempt in range(2):
        try:
            raw = await client.complete_json(
                JUDGE_SYSTEM, json.dumps(payload, ensure_ascii=False),
                meta={"role": "judge", "turn_id": turn_id, "thread_id": thread["id"]})
            out = JudgeOutput.model_validate(raw)
            break
        except ServiceError as e:
            if e.code != "invalid_output" or attempt == 1:
                raise
        except ValidationError as e:
            if attempt == 1:
                raise ServiceError("invalid_output", "提取结果无法校验", 502, retryable=True) from e

    content_norm = _strip_ws(content)
    candidate_ids = {i["id"] for i in mem["items"]}
    changes, clar = [], None
    receipts: list[dict] = []
    applied_profile = 0
    status_zh = {"todo": "待办", "doing": "进行中", "blocked": "阻塞",
                 "done": "已完成", "cancelled": "已取消"}

    def _update_receipt(payload: dict, reason: str | None = None) -> dict:
        kind = payload.get("kind")
        value = payload.get("value") or {}
        if kind == "task":
            text = f"任务 · {value.get('title', '')} · {status_zh.get(value.get('status'), value.get('status', ''))}"
        elif kind == "focus":
            text = "优先事项 · " + ("已更新" if value.get("task_id") else "已清空")
        elif kind == "decision":
            text = f"决定 · {value.get('text', '')}"
        else:
            text = "周报偏好 · " + "、".join(value.get("sections") or [])
        scope = "personal" if payload.get("scope") == "personal" else "project"
        if reason:
            return {"type": "review", "text": text + "（待审核）", "reason": reason,
                    "scope": scope, "evidence_message_id": message_id}
        return {"type": "memory", "kind": kind, "text": text, "scope": scope,
                "evidence_message_id": message_id}

    for u in out.updates:
        payload_u = {"type": "project", "kind": u.kind, "item_id": u.item_id,
                     "item_key": u.item_key, "value": u.value, "scope": u.scope}
        evidence_ok = bool(u.evidence) and _strip_ws(u.evidence) in content_norm
        candidate_ok = u.item_id is None or u.item_id in candidate_ids
        if review.is_suppressed(conn, payload_u, project_id):
            continue
        if not evidence_ok or not candidate_ok:
            rid = review.enqueue(conn, turn_id, project_id, payload_u,
                                 [{"message_id": message_id, "quote": u.evidence}],
                                 "证据不足" if not evidence_ok else "候选不匹配")
            receipts.append({**_update_receipt(payload_u, "证据不足" if not evidence_ok else "候选不匹配"),
                             "review_id": rid})
            continue
        if review_mode == "manual" or u.confidence != "high" or u.sensitive:
            reason = ("全人工审核" if review_mode == "manual"
                      else ("敏感候选" if u.sensitive else "低置信"))
            rid = review.enqueue(conn, turn_id, project_id, payload_u,
                                 [{"message_id": message_id, "quote": u.evidence}], reason)
            receipts.append({**_update_receipt(payload_u, reason), "review_id": rid})
            continue
        if u.kind == "focus" and (u.value or {}).get("task_id"):
            task = next((i for i in mem["items"] if i["id"] == u.value["task_id"]), None)
            status = (task or {}).get("value", {}).get("status")
            if status not in ms.FOCUS_ELIGIBLE_STATUSES:
                options = [{"item_id": c["id"], "label": c["value"]["title"]}
                           for c in mem["items"] if c["kind"] == "task"
                           and c["value"].get("status") in ms.FOCUS_ELIGIBLE_STATUSES]
                zh = status_zh.get(status, status)
                clar = {"question": f"「{(task or {}).get('value', {}).get('title', '该任务')}」当前为{zh}，"
                                    f"不能作为优先事项。要改为其他任务吗？",
                        "options": options, "kind": "focus_target"}
                continue
        changes.append({"kind": u.kind, "item_id": u.item_id, "item_key": u.item_key,
                        "value": u.value, "scope": u.scope, "evidence": u.evidence})
    for c in out.profile_claims:
        payload_c = {"type": "profile", "dimension": c.dimension, "claim_key": c.claim_key,
                     "text": c.text, "value": c.value, "aliases": c.aliases, "scope": c.scope}
        evidence_ok = bool(c.evidence) and _strip_ws(c.evidence) in content_norm
        if review.is_suppressed(conn, payload_c, project_id):
            continue
        scope = "personal" if c.scope == "personal" else "project"
        base = {"type": "profile", "dimension": c.dimension, "text": c.text,
                "scope": scope, "evidence_message_id": message_id}
        if not evidence_ok:
            rid = review.enqueue(conn, turn_id, project_id, payload_c,
                                 [{"message_id": message_id, "quote": c.evidence}], "证据不足")
            receipts.append({**base, "type": "review", "text": c.text + "（待审核）",
                             "reason": "证据不足", "review_id": rid})
            continue
        if review_mode == "manual" or c.confidence != "high" or c.sensitive:
            reason = ("全人工审核" if review_mode == "manual"
                      else ("敏感候选" if c.sensitive else "低置信"))
            rid = review.enqueue(conn, turn_id, project_id, payload_c,
                                 [{"message_id": message_id, "quote": c.evidence}], reason)
            receipts.append({**base, "type": "review", "text": c.text + "（待审核）",
                             "reason": reason, "review_id": rid})
            continue
        res = profile.apply_claim(conn, {**payload_c, "evidence": c.evidence},
                                  source_kind="judge", source_ref=turn_id,
                                  thread_id=thread["id"], message_id=message_id,
                                  project_id=project_id)
        applied_profile += 1
        action = {"created": "created", "superseded": "updated",
                  "reinforced": "reinforced"}.get(res["action"], "updated")
        receipts.append({**base, "claim_id": res["claim_id"], "version": res["version"],
                         "action": action})
    if out.clarifications and clar is None:
        clar = out.clarifications[0].model_dump()
    commit_result = ms.commit_changes(
        conn, event["id"], project_id, changes, clarification=clar,
        reply_text=out.reply_notes, turn_id=turn_id)
    for a in commit_result["applied"]:
        action = "cleared" if a.get("auto_cleared") else \
            ("created" if a.get("previous_value") is None else "updated")
        value = a.get("value") or {}
        if a["kind"] == "task":
            text = f"任务 · {value.get('title', '')} · {status_zh.get(value.get('status'), value.get('status', ''))}"
        elif a["kind"] == "focus":
            text = "优先事项 · " + ("已更新" if value.get("task_id") else "已清空")
        elif a["kind"] == "decision":
            text = f"决定 · {value.get('text', '')}"
        else:
            text = "周报偏好 · " + "、".join(value.get("sections") or [])
        receipts.insert(0, {"type": "memory", "kind": a["kind"], "item_id": a["item_id"],
                            "version": a["version"], "action": action,
                            "scope": "personal" if a["kind"] == "report_preference"
                            and a.get("item_key") else "project",
                            "text": text, "evidence_message_id": message_id})
    conn.execute("UPDATE turns SET receipts_json=?, updated_at=? WHERE id=?",
                 (ms.jdumps(receipts), ms.now_ms(), turn_id))
    saved = ms.jloads(ms.get_event(conn, event["id"])["result_json"]) or {}
    extraction = {
        "project_applied": len(commit_result["applied"]),
        "profile_applied": sum(1 for r in receipts if r["type"] == "profile"
                               and r.get("action") in ("created", "updated")),
        "profile_reinforced": sum(1 for r in receipts if r["type"] == "profile"
                                  and r.get("action") == "reinforced"),
        "review_queued": sum(1 for r in receipts if r["type"] == "review"),
        "noop": commit_result["status"] == "noop" and not receipts,
    }
    saved["receipts"] = receipts
    saved["extraction"] = extraction
    conn.execute("UPDATE memory_events SET result_json=? WHERE id=?",
                 (ms.jdumps(saved), event["id"]))
    bus.publish(key, {"type": "judged", "turn_id": turn_id,
                      "applied": len(commit_result["applied"]), "profile": applied_profile,
                      "review_pending": review.pending_count(conn),
                      "clarification": bool(clar),
                      "event_status": commit_result["status"],
                      "extraction": extraction, "receipts": receipts})
