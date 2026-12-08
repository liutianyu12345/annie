"""启动配置。API Key 只由本地后端读取，不进入渲染进程、提示词或日志。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def default_data_dir() -> Path:
    override = os.environ.get("PERSONAL_AGENT_DATA_DIR")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "PersonalAgent"


@dataclass(frozen=True)
class ModelConfig:
    base_url: str | None
    api_key: str | None
    model: str | None

    @property
    def ready(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    @classmethod
    def from_env(cls) -> "ModelConfig":
        return cls(
            base_url=os.environ.get("PERSONAL_AGENT_BASE_URL") or None,
            api_key=os.environ.get("PERSONAL_AGENT_API_KEY") or None,
            model=os.environ.get("PERSONAL_AGENT_MODEL") or None,
        )

    def public_status(self) -> dict:
        """脱敏的配置状态，绝不包含 api_key。"""
        missing = [
            name
            for name, val in (
                ("PERSONAL_AGENT_BASE_URL", self.base_url),
                ("PERSONAL_AGENT_API_KEY", self.api_key),
                ("PERSONAL_AGENT_MODEL", self.model),
            )
            if not val
        ]
        return {
            "configured": self.ready,
            "model": self.model,
            "missing": missing,
        }
