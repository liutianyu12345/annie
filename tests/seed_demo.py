"""为会话页改版验收准备真实测试会话（幂等）。

用法：G:\\anaconda3\\python.exe tests/seed_demo.py [--data-dir 路径]
默认写入 %LOCALAPPDATA%/PersonalAgent。种子内容：
- 项目 Continuum（根目录 G:\\Continuum）：最新会话以「按文档实施本地Agent助手项目」开篇，
  含任务建立回执、登录完成+CSV/PDF 追问（needs_clarification）、
  含行内代码与围栏 powershell 代码块的助手消息；另有更早的历史会话。
- 项目 示例项目B：一个会话，用于工作区树与隔离回归。
"""
from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import db, memory_service as ms  # noqa: E402
from backend.config import default_data_dir  # noqa: E402

MARKER = "按文档实施本地Agent助手项目"


def rid():
    return str(uuid.uuid4())


def seed(conn, data_dir: Path):
    try:
        proj = ms.create_project(conn, "Continuum", str(ROOT))
    except Exception:
        proj = next(p for p in ms.list_projects(conn)
                    if p["root_path"] == ms.normalize_root(ROOT))
    pid = proj["id"]
    for t in ms.list_threads(conn, pid):
        msgs = ms.list_messages(conn, t["id"])
        if msgs and msgs[0]["content"] == MARKER:
            print("已存在种子会话，跳过。")
            return

    # 历史会话（先建，保证验收会话是最新会话）
    t2 = ms.create_thread(conn, pid)
    ms.add_message(conn, t2["id"], "user", "周报引用核对")
    ms.add_message(conn, t2["id"], "assistant", "上周报告引用均可定位到记忆版本与 Git 提交。")

    t1 = ms.create_thread(conn, pid)
    ms.add_message(conn, t1["id"], "user", MARKER)

    def chat(content, changes, clarification=None, reply=None):
        recv = ms.receive_chat(conn, t1["id"], content, rid())
        ms.commit_changes(conn, recv["event"]["id"], pid, changes,
                          reply_text=reply or "", clarification=clarification)
        if reply:
            ms.add_message(conn, t1["id"], "assistant", reply)

    chat("先做登录，之后做 CSV 导出和 PDF 导出", [
        {"kind": "task", "item_key": "login", "value": {"title": "登录", "status": "doing"}},
        {"kind": "task", "item_key": "csv-export", "value": {"title": "CSV 导出"}},
        {"kind": "task", "item_key": "pdf-export", "value": {"title": "PDF 导出"}},
        {"kind": "focus", "value": {"task_key": "login"}},
    ], reply="已记录任务，当前优先登录。")
    mem = ms.list_memories(conn, pid)
    login = next(i for i in mem["items"] if i["item_key"] == "login")
    csv = next(i for i in mem["items"] if i["item_key"] == "csv-export")
    pdf = next(i for i in mem["items"] if i["item_key"] == "pdf-export")
    chat("登录已完成，接下来做导出", [
        {"kind": "task", "item_id": login["id"], "value": {"status": "done"}},
    ], clarification={
        "question": "接下来做 CSV 导出，还是 PDF 导出？",
        "options": [{"item_id": csv["id"], "label": "CSV 导出"},
                    {"item_id": pdf["id"], "label": "PDF 导出"}],
        "kind": "focus_target",
    }, reply="已更新登录为完成。接下来做 CSV 导出，还是 PDF 导出？")

    ms.add_message(conn, t1["id"], "assistant",
                   "桌面端已正常退出（exit 0）。确认后端是否随之清理：\n\n"
                   "确认完毕：桌面端关闭时后端进程已一并退出，端口 8765 已释放，"
                   "无残留进程——退出清理逻辑工作正常。")
    ms.add_message(conn, t1["id"], "assistant",
                   "保存后重启桌面端（关闭窗口再打开，或运行 `start-desktop.ps1`），"
                   "到「模型状态」页点「连接检查」确认连通。\n\n"
                   "```powershell\nG:\\Continuum\\start-desktop.ps1\n```\n\n"
                   "如果想启用 AI 聊天提取和周报生成，记得先在 `G:\\Continuum\\.env` "
                   "里填好模型服务三项配置（`PERSONAL_AGENT_BASE_URL` / `API_KEY` / `MODEL`），"
                   "再启动桌面端并在「模型状态」页做连接检查。")
    ms.add_message(conn, t1["id"], "assistant", "以上为本次会话的验收样例数据。")

    # 项目 B
    root_b = data_dir / "demo-b"
    root_b.mkdir(parents=True, exist_ok=True)
    (root_b / "note.md").write_text("# B\n", encoding="utf-8")
    try:
        pb = ms.create_project(conn, "示例项目B", str(root_b))
    except Exception:
        pb = next(p for p in ms.list_projects(conn)
                  if p["root_path"] == ms.normalize_root(root_b))
    tb = ms.create_thread(conn, pb["id"])
    ms.add_message(conn, tb["id"], "user", "导出格式讨论")
    ms.add_message(conn, tb["id"], "assistant", "项目B的导出格式另行决定。")
    print(f"种子完成：项目 {pid} 验收会话 {t1['id']}（含追问与代码块）、历史会话 {t2['id']}；项目B {pb['id']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args()
    data_dir = Path(args.data_dir) if args.data_dir else default_data_dir()
    db_path = data_dir / "agent.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        seed(conn, data_dir)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
