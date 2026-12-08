"""清理早期 HTTP 端到端测试遗留的演示项目（仅删除该测试数据，幂等）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import db, memory_service as ms  # noqa: E402
from backend.config import default_data_dir  # noqa: E402

conn = db.connect(default_data_dir() / "agent.db")
targets = [p for p in ms.list_projects(conn) if p["name"] == "演示项目"]
for p in targets:
    pid = p["id"]
    with ms.transaction(conn):
        tids = [r["id"] for r in conn.execute(
            "SELECT id FROM threads WHERE project_id=?", (pid,))]
        for tid in tids:
            mids = [r["id"] for r in conn.execute(
                "SELECT id FROM messages WHERE thread_id=?", (tid,))]
            for mid in mids:
                eids = [r["id"] for r in conn.execute(
                    "SELECT id FROM memory_events WHERE source_message_id=?", (mid,))]
                for eid in eids:
                    conn.execute("DELETE FROM memory_versions WHERE event_id=?", (eid,))
                    conn.execute("DELETE FROM memory_events WHERE reply_to_event_id=?", (eid,))
                    conn.execute("DELETE FROM memory_events WHERE id=?", (eid,))
                conn.execute("DELETE FROM messages WHERE id=?", (mid,))
            conn.execute("DELETE FROM threads WHERE id=?", (tid,))
        iids = [r["id"] for r in conn.execute(
            "SELECT id FROM memory_items WHERE project_id=?", (pid,))]
        for iid in iids:
            conn.execute("DELETE FROM memory_versions WHERE item_id=?", (iid,))
            conn.execute("DELETE FROM memory_items WHERE id=?", (iid,))
        conn.execute("DELETE FROM memory_events WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM report_runs WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    print(f"已清理遗留演示项目 id={pid}")
if not targets:
    print("无遗留演示项目。")
conn.close()
