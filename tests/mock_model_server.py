"""本地 OpenAI 兼容 mock 模型服务（仅联调/验收用，端口 8799）。

规则（按请求 payload 判定，模拟真实 Chat Completions 协议）：
- 认证：Bearer sk-stub-key，否则 401。
- 资料 Agent（payload 含 observations）：首轮返回 read_notes+read_git_log 工具调用，
  次轮返回 done 与缺口。
- 报告草稿（payload 含 pool 与 sections）：按证据池生成带来源 ID 的草稿。
- 聊天（payload 含 user_message）：
  * 含「限流演示」：首次 429，其后返回任务提取（用于重试回归）。
  * 补答（reply_context 非空）且消息含 CSV：返回 focus 更新指向 csv-export。
  * 其余：noop 回答。
"""
from __future__ import annotations

import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8799
KEY = "sk-stub-key"
RATE_COUNT: dict[str, int] = {}
EXTRACTION_COUNT: dict[str, int] = {}


def extract_payload(messages):
    """新版聊天消息为多条 system + 历史 + 最后一条 user JSON；取最后可解析的 user JSON。"""
    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        try:
            data = json.loads(m.get("content") or "")
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    last_user = next((m.get("content") or "" for m in reversed(messages)
                      if m.get("role") == "user"), "")
    return {"user_message": last_user}


def chat_response(payload: dict) -> dict:
    """judge 路径的结构化输出。"""
    msg = payload.get("user_message", "")
    if msg == "你好":
        time.sleep(1.3)
        return {"updates": [], "clarifications": [], "profile_claims": []}
    if "提取重试演示" in msg:
        count = EXTRACTION_COUNT.get(msg, 0) + 1
        EXTRACTION_COUNT[msg] = count
        if count == 1:
            return {"__status": 401}
    if "待审演示" in msg:
        return {"updates": [], "profile_claims": [
            {"dimension": "fact", "claim_key": "review-demo",
             "text": "待审核演示偏好", "evidence": msg, "confidence": "medium"}]}
    if "Python 新手" in msg or "学习 Python" in msg:
        return {"updates": [], "profile_claims": [
            {"dimension": "experience", "claim_key": "python-level",
             "text": "Python 新手，正在学习 Python", "evidence": msg,
             "confidence": "high", "sensitive": False, "scope": "personal"}]}
    if "限流演示" in msg:
        return {"updates": [
            {"kind": "task", "item_key": "rate-demo", "value": {"title": "限流演示"},
             "evidence": "限流演示"}]}
    if payload.get("reply_context") and "CSV" in msg:
        tasks = {m["item_key"]: m for m in payload.get("current_memories", [])
                 if m["kind"] == "task"}
        csv = tasks.get("csv-export")
        if csv:
            return {"updates": [
                {"kind": "focus", "value": {"task_id": csv["id"]}, "evidence": "CSV"}]}
    return {"updates": []}


def evidence_response(payload: dict) -> dict:
    if not payload.get("observations"):
        return {"tool_calls": [{"tool": "read_notes", "args": {}},
                               {"tool": "read_git_log", "args": {}}], "done": False}
    gaps = []
    for o in payload["observations"]:
        gaps.extend(o["result"].get("gaps", []))
    return {"done": True, "evidence": [], "gaps": gaps}


def draft_response(payload: dict) -> dict:
    pool = payload.get("pool", [])
    ids = [e["id"] for e in pool]
    note_ids = [e["id"] for e in pool if e["type"] == "note"]
    mem_ids = [e["id"] for e in pool if e["type"] == "memory"]
    sections = []
    for title in payload.get("sections", []):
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


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path.rstrip("/") != "/v1/chat/completions":
            self.send_error(404)
            return
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {KEY}":
            body = json.dumps({"error": {"message": "invalid key"}}).encode()
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = req["messages"]
        if len(messages) == 1:
            # 连接检查：单条 user 消息，返回简短文本
            out = {"__text": "OK"}
        else:
            system = messages[0]["content"]
            user = extract_payload(messages)
            if "记忆 judge" in system:
                out = chat_response(user)
            elif "pool" in user and "sections" in user:
                out = draft_response(user)
            elif "资料 Agent" in system:
                out = evidence_response(user)
            else:
                # V2 回复路径：自由文本；限流演示内容在回复调用上失败
                msg = user.get("user_message", "")
                if "限流演示" in msg:
                    n = RATE_COUNT.get(msg, 0) + 1
                    RATE_COUNT[msg] = n
                    if n <= 3:
                        out = {"__status": 429}
                    else:
                        out = {"__text": "已记录限流演示任务。"}
                else:
                    if "出几个" in msg and "Python" in msg:
                        out = {"__text": (
                            "你是 Python 新手，先从基础题开始，不用急着写复杂项目：\n\n"
                            "1. 变量与类型：交换 a、b 两个变量的值，再用 print 输出。\n"
                            "2. 列表：把 [3, 1, 3, 2, 1] 去重并保持原顺序。\n"
                            "3. 字符串：统计一句英文里每个字符出现的次数。\n"
                            "4. 循环：打印 1 到 100 之间所有偶数的和。\n\n"
                            "建议先做第 1、2 题，做完把代码发给我，我按你的写法讲。")}
                    elif "学习 Python" in msg:
                        out = {"__text": "Python 挺适合边学边写。你现在在学哪一块？我可以按你的进度给个小练习。"}
                    else:
                        out = {"__text": "收到。"}
        status = out.pop("__status", 200)
        content = out.pop("__text", None)
        if content is None:
            content = json.dumps(out, ensure_ascii=False)
        if req.get("stream"):
            self._stream(status, content, req)
            return
        body = json.dumps({
            "id": "chatcmpl-stub", "object": "chat.completion",
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
        }).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _stream(self, status, content, req):
        import time as _time
        user_msg = ""
        try:
            payload = extract_payload(req["messages"])
            user_msg = payload.get("user_message", "")
        except Exception:
            pass
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if "停止演示" in user_msg:
            parts = [("生成中的内容…", 0.5) for _ in range(12)]
        else:
            text = content or "收到。"
            size = max(1, (len(text) + 2) // 3)
            parts = [(text[i:i + size], 0.12) for i in range(0, len(text), size)]
        for part, delay in parts:
            chunk = {"id": "chatcmpl-stub", "object": "chat.completion.chunk",
                     "choices": [{"index": 0, "delta": {"content": part},
                                  "finish_reason": None}]}
            self.wfile.write(
                f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
            _time.sleep(delay)
        final = {"id": "chatcmpl-stub", "object": "chat.completion.chunk",
                 "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 20, "completion_tokens": 30,
                           "total_tokens": 50}}
        self.wfile.write(f"data: {json.dumps(final)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


if __name__ == "__main__":
    print(f"mock model server on 127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
