"""消费计量：每调用 usage 落库＋轮次/会话/日/模型聚合＋单价费用（仅配置后）。"""
from __future__ import annotations

from datetime import datetime

from . import memory_service as ms


def _local_day(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000).date().isoformat()


class Metering:
    def __init__(self, conn, store=None):
        self.conn = conn
        self.store = store

    def record(self, *, role: str, provider_id=None, model=None, usage: dict | None,
               seconds: float, turn_id=None, thread_id=None, run_id=None, error_code=None):
        u = usage or {}
        reported = 1 if usage else 0
        cached = u.get("cached_tokens")
        self.conn.execute(
            """INSERT INTO model_calls(turn_id, thread_id, run_id, role, provider_id, model,
                   input_tokens, output_tokens, total_tokens, cached_tokens, cache_write_tokens,
                   seconds, usage_reported, error_code, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (turn_id, thread_id, run_id, role, provider_id, model,
             u.get("input_tokens", 0) or 0, u.get("output_tokens", 0) or 0,
             u.get("total_tokens", 0) or 0, cached, u.get("cache_write_tokens"),
             seconds, reported, error_code, ms.now_ms()))

    def _cost(self, model: str, inp: int, out: int) -> float | None:
        prices = self.store.prices() if self.store else {}
        pr = prices.get(model)
        if not pr:
            return None
        return (inp * (pr.get("input_per_m") or 0) + out * (pr.get("output_per_m") or 0)) / 1_000_000

    def summary(self, group: str = "day", frm: str | None = None, to: str | None = None) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM model_calls ORDER BY created_at").fetchall()
        buckets: dict[str, dict] = {}
        for r in rows:
            day = _local_day(r["created_at"])
            if frm and day < frm:
                continue
            if to and day > to:
                continue
            key = day if group == "day" else (r["model"] or "unknown")
            b = buckets.setdefault(key, {"key": key, "calls": 0, "input": 0, "output": 0,
                                         "cached": 0, "total": 0, "seconds": 0.0,
                                         "reported_calls": 0, "cost": 0.0, "has_cost": False})
            b["calls"] += 1
            b["input"] += r["input_tokens"]
            b["output"] += r["output_tokens"]
            b["cached"] += r["cached_tokens"] or 0
            b["total"] += r["total_tokens"]
            b["seconds"] += r["seconds"]
            if r["usage_reported"]:
                b["reported_calls"] += 1
                c = self._cost(r["model"], r["input_tokens"], r["output_tokens"])
                if c is not None:
                    b["cost"] += c
                    b["has_cost"] = True
        out = list(buckets.values())
        out.sort(key=lambda b: b["key"])
        for b in out:
            b["seconds"] = round(b["seconds"], 3)
            b["cost"] = round(b["cost"], 6) if b["has_cost"] else None
        return out

    def calls(self, thread_id=None, run_id=None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM model_calls WHERE 1=1"
        args = []
        if thread_id is not None:
            sql += " AND thread_id=?"
            args.append(thread_id)
        if run_id is not None:
            sql += " AND run_id=?"
            args.append(run_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.conn.execute(sql, args)]

    def turn_usage(self, turn_id: int) -> dict | None:
        rows = self.conn.execute(
            "SELECT * FROM model_calls WHERE turn_id=?", (turn_id,)).fetchall()
        if not rows:
            return None
        reported = [r for r in rows if r["usage_reported"]]
        return {
            "total_tokens": sum(r["total_tokens"] for r in rows),
            "input_tokens": sum(r["input_tokens"] for r in rows),
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "cached_tokens": sum(r["cached_tokens"] or 0 for r in reported),
            "seconds": round(sum(r["seconds"] for r in rows), 3),
            "calls": len(rows),
            "usage_reported": bool(reported),
            "models": list(dict.fromkeys(r["model"] for r in rows if r["model"])),
        }

    def stats(self, thread_id: int) -> dict:
        turns = self.conn.execute(
            "SELECT COUNT(*) c FROM turns WHERE thread_id=?", (thread_id,)).fetchone()["c"]
        rows = self.conn.execute(
            "SELECT * FROM model_calls WHERE thread_id=?", (thread_id,)).fetchall()
        last = rows[-1]["model"] if rows else None
        return {"turns": turns,
                "total_tokens": sum(r["total_tokens"] for r in rows),
                "seconds": round(sum(r["seconds"] for r in rows), 3),
                "calls": len(rows), "last_model": last,
                "usage_reported": any(r["usage_reported"] for r in rows)}
