"""可替换的测试模型客户端：脚本化响应，支持故障注入。"""
from __future__ import annotations

import json


class FakeModelClient:
    """responses 为队列：dict（直接返回）、callable(payload)->dict、Exception（抛出）。

    callable 收到解析后的 user payload（含 current_memories 等），便于按候选 id 构造输出。
    """

    def __init__(self, responses=None, check_result=None):
        self.responses = list(responses or [])
        self.calls = []
        self.check_result = check_result or {
            "configured": True, "model": "fake-model", "missing": [], "ok": True}
        self.config = type("Cfg", (), {
            "public_status": lambda self_: {"configured": True, "model": "fake-model", "missing": []}
        })()

    def push(self, response):
        self.responses.append(response)

    async def complete_json(self, system: str, user: str, *, task_id=None, max_tokens=2000,
                            meta=None, messages=None, thinking_level=None):
        self.calls.append({"system": system, "user": user, "task_id": task_id,
                           "kind": "json", "meta": meta, "messages": messages,
                           "thinking_level": thinking_level})
        if not self.responses:
            raise AssertionError("FakeModelClient 没有更多脚本化响应")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            payload = json.loads(user)
            out = r(payload)
            if hasattr(out, "__await__"):
                out = await out
            return out
        return r

    async def complete_text(self, system: str, user: str, *, task_id=None, max_tokens=2000,
                            meta=None, messages=None, thinking_level=None):
        """V2 回复路径：队列头为 str 时消费，否则返回默认回复（不消费 judge 脚本）。"""
        self.calls.append({"system": system, "user": user, "task_id": task_id,
                           "kind": "text", "meta": meta, "messages": messages,
                           "thinking_level": thinking_level})
        if self.responses and isinstance(self.responses[0], str):
            return self.responses.pop(0)
        if self.responses and isinstance(self.responses[0], Exception):
            raise self.responses.pop(0)
        return "收到。"

    async def complete_text_stream(self, system: str, user: str, *, task_id=None,
                                   max_tokens=2000, meta=None, on_delta=None,
                                   messages=None, thinking_level=None):
        """测试用流式：队列头为 str 时整段回调，否则默认回复。"""
        self.calls.append({"system": system, "user": user, "task_id": task_id,
                           "kind": "stream", "meta": meta, "messages": messages,
                           "thinking_level": thinking_level})
        if self.responses and isinstance(self.responses[0], str):
            text = self.responses.pop(0)
        elif self.responses and isinstance(self.responses[0], Exception):
            raise self.responses.pop(0)
        else:
            text = "收到。"
        if on_delta is not None:
            res = on_delta(text)
            if hasattr(res, "__await__"):
                await res
        return text

    async def check(self):
        return self.check_result
