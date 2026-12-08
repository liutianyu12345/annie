"""示例项目夹具：Markdown 笔记 + 指定日期的 Git 提交。"""
from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path


def _git(root: Path, *args, env_extra=None):
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "Tester", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "Tester", "GIT_COMMITTER_EMAIL": "t@example.com"}
    if env_extra:
        env.update(env_extra)
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env,
                          timeout=30)


def set_mtime(path: Path, day: str):
    ts = datetime.fromisoformat(f"{day}T12:00:00").timestamp()
    os.utime(path, (ts, ts))


def make_sample_project(root: Path, *, with_git: bool = True,
                        note_day: str = "2026-12-02",
                        commit_days=("2026-12-01", "2026-12-03"),
                        note_name: str = "progress.md") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    notes = root / "notes"
    notes.mkdir(exist_ok=True)
    note = notes / note_name
    note.write_text("# 进展\n\n- 登录已完成\n- CSV 导出进行中\n", encoding="utf-8")
    set_mtime(note, note_day)
    readme = root / "README.md"
    readme.write_text("# 示例项目\n", encoding="utf-8")
    set_mtime(readme, note_day)
    if with_git:
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        for i, day in enumerate(commit_days):
            if i > 0:
                (root / f"f{i}.txt").write_text(f"change {i}\n", encoding="utf-8")
                _git(root, "add", "-A")
            stamp = f"{day}T10:00:00"
            _git(root, "commit", "-q", "-m", f"提交 {day}：项目进展",
                 env_extra={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return root
