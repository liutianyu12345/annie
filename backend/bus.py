"""线程级事件总线：SSE 推送 turn/judge/clarification/review 进度。"""
from __future__ import annotations

import asyncio


class EventBus:
    def __init__(self):
        self._subs: dict[str, list[asyncio.Queue]] = {}

    def subscribe(self, key: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs.setdefault(key, []).append(q)
        return q

    def unsubscribe(self, key: str, q: asyncio.Queue):
        lst = self._subs.get(key, [])
        if q in lst:
            lst.remove(q)

    def publish(self, key: str, event: dict):
        for q in self._subs.get(key, []):
            q.put_nowait(event)
