"""Skills 加载器：启动时注册文件夹元数据，命中任务后加载正文与资源。

遵循 Agent Skills 的渐进披露：先读 name/description，命中后再读正文与 assets。
"""
from __future__ import annotations

import re
from pathlib import Path

from .errors import ServiceError


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, m.group(2)


class SkillLoader:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.skills: dict[str, dict] = {}

    def register_all(self) -> dict[str, dict]:
        self.skills.clear()
        if not self.root.is_dir():
            return self.skills
        for skill_dir in sorted(self.root.iterdir()):
            md = skill_dir / "SKILL.md"
            if not skill_dir.is_dir() or not md.is_file():
                continue
            meta, _ = _parse_frontmatter(md.read_text(encoding="utf-8"))
            name = meta.get("name") or skill_dir.name
            self.skills[name] = {
                "name": name,
                "description": meta.get("description", ""),
                "dir": str(skill_dir),
            }
        return self.skills

    def load(self, name: str) -> dict:
        if name not in self.skills:
            raise ServiceError("not_found", f"Skill 未注册：{name}", 404)
        skill_dir = Path(self.skills[name]["dir"])
        meta, body = _parse_frontmatter(
            (skill_dir / "SKILL.md").read_text(encoding="utf-8"))
        return {"meta": {**self.skills[name], **meta}, "body": body}

    def load_asset(self, name: str, relpath: str) -> str:
        if name not in self.skills:
            raise ServiceError("not_found", f"Skill 未注册：{name}", 404)
        skill_dir = Path(self.skills[name]["dir"]).resolve()
        target = (skill_dir / relpath).resolve()
        if not str(target).startswith(str(skill_dir)):
            raise ServiceError("scope_error", "资源路径越界")
        if not target.is_file():
            raise ServiceError("not_found", f"资源不存在：{relpath}", 404)
        return target.read_text(encoding="utf-8")
