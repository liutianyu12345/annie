"""本地工具：笔记读取、Git 摘录、报告导出。文件访问受项目根目录约束。"""
from __future__ import annotations

import os
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

from .errors import ServiceError


def _safe_path(root: str | Path, rel: str) -> Path:
    root = Path(root).resolve()
    target = (root / rel).resolve()
    root_s = os.path.normcase(str(root))
    target_s = os.path.normcase(str(target))
    if target_s != root_s and not target_s.startswith(root_s + os.sep):
        raise ServiceError("scope_error", f"路径越出项目目录：{rel}")
    return target


def _local_date(ts: float) -> str:
    return datetime.fromtimestamp(ts).date().isoformat()


def read_notes(root: str | Path, rel_paths: list[str] | None = None,
               start_date: str | None = None, end_date: str | None = None,
               max_files: int = 20, excerpt_lines: int = 30) -> dict:
    """读取项目内 Markdown 笔记，返回相对路径、行号摘录与本地日期。

    日期范围按 [start_date, end_date) 过滤笔记修改时间。
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise ServiceError("invalid_directory", "项目目录不可访问")
    notes, gaps = [], []
    candidates: list[Path] = []
    if rel_paths:
        for rel in rel_paths:
            try:
                p = _safe_path(root, rel)
            except ServiceError:
                gaps.append(f"笔记路径越界被拒绝：{rel}")
                continue
            if not p.is_file():
                gaps.append(f"笔记不存在或不可读：{rel}")
                continue
            if p.suffix.lower() not in (".md", ".markdown"):
                gaps.append(f"不是 Markdown 笔记：{rel}")
                continue
            candidates.append(p)
    else:
        for p in root.rglob("*.md"):
            if any(part.startswith(".") for part in p.relative_to(root).parts):
                continue
            try:
                resolved = _safe_path(root, p.relative_to(root).as_posix())
                if resolved.is_file():
                    candidates.append(p)
            except (ServiceError, OSError):
                continue
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        candidates = candidates[:max_files]
    for p in candidates:
        try:
            mdate = _local_date(p.stat().st_mtime)
            if start_date and mdate < start_date:
                continue
            if end_date and mdate >= end_date:
                continue
            text = p.read_text(encoding="utf-8", errors="replace") if excerpt_lines else ""
        except OSError:
            gaps.append(f"笔记不可读：{p.relative_to(root).as_posix()}")
            continue
        lines = text.splitlines()[:excerpt_lines]
        excerpt = "\n".join(f"{i + 1}: {ln}" for i, ln in enumerate(lines))
        notes.append({
            "path": p.relative_to(root).as_posix(),
            "date": mdate,
            "start_line": 1,
            "end_line": max(len(lines), 1),
            "excerpt": excerpt,
        })
    if not notes and candidates:
        gaps.append("所选日期范围内没有修改过的笔记")
    if not candidates and not rel_paths:
        gaps.append("项目内没有 Markdown 笔记")
    return {"notes": notes, "gaps": gaps}


def read_git_log(root: str | Path, start_date: str | None = None,
                 end_date: str | None = None, max_commits: int = 50) -> dict:
    """读取项目 Git 提交摘录，按本地日期过滤 [start_date, end_date)。"""
    root = Path(root).resolve()
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
            capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return {"commits": [], "gaps": ["Git 不可用，无法读取提交记录"]}
    if probe.returncode != 0:
        return {"commits": [], "gaps": ["项目没有 Git 仓库"]}
    cmd = ["git", "-C", str(root), "log", f"-n{max_commits}",
           "--date=short", "--pretty=format:%H%x1f%ad%x1f%s"]
    if start_date:
        cmd.append(f"--since={start_date} 00:00:00")
    if end_date:
        cmd.append(f"--until={end_date} 00:00:00")
    cmd.extend(["--", "."])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return {"commits": [], "gaps": ["Git 记录读取超时或失败"]}
    if proc.returncode != 0:
        return {"commits": [], "gaps": ["Git 记录读取失败（可能没有任何提交）"]}
    commits = []
    for line in proc.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 3:
            continue
        h, d, subject = parts
        if start_date and d < start_date:
            continue
        if end_date and d >= end_date:
            continue
        commits.append({"hash": h, "date": d, "subject": subject})
    gaps = [] if commits else ["所选日期范围内没有 Git 提交"]
    return {"commits": commits, "gaps": gaps}


def export_report(exports_dir: str | Path, project_id: int, run_id: int,
                  markdown: str) -> str:
    """写入 exports/<project_id>/<run_id>.md；同目录临时文件原子提交。"""
    if not isinstance(project_id, int) or not isinstance(run_id, int):
        raise ServiceError("validation_error", "导出路径参数不合法")
    target_dir = Path(exports_dir) / str(project_id)
    target = target_dir / f"{run_id}.md"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(target_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(markdown)
            os.replace(tmp, target)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    except OSError as e:
        raise ServiceError("export_failed",
                           f"报告生成后未能保存文件：{e}。请检查输出目录的可写状态后重试。",
                           500, retryable=True)
    return str(target)
