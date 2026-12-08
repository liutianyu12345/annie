"""共享夹具：临时数据库、示例项目目录。"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import db, memory_service as ms  # noqa: E402


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "data" / "agent.db"
    db.init_db(path)
    return path


@pytest.fixture()
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


@pytest.fixture()
def project(conn, tmp_path):
    root = tmp_path / "proj-a"
    root.mkdir()
    return ms.create_project(conn, "示例项目A", str(root))


@pytest.fixture()
def project2(conn, tmp_path):
    root = tmp_path / "proj-b"
    root.mkdir()
    return ms.create_project(conn, "示例项目B", str(root))


def rid() -> str:
    return str(uuid.uuid4())


def chat_update(conn, thread: dict, content: str, changes: list[dict],
                request_id: str | None = None, **commit_kw):
    """固定结构化输入走完整接收→提交流程。"""
    recv = ms.receive_chat(conn, thread["id"], content, request_id or rid())
    if recv["replayed"]:
        return recv
    result = ms.commit_changes(conn, recv["event"]["id"], thread["project_id"],
                               changes, **commit_kw)
    return {"replayed": False, "event_id": recv["event"]["id"],
            "message_id": recv["message_id"], "result": result}
