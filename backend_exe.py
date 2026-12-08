"""PyInstaller 入口：自包含后端 exe（安装包内置）。"""
from __future__ import annotations

import os

import uvicorn

from backend.main import create_app


def main():
    port = int(os.environ.get("PERSONAL_AGENT_PORT", "8765"))
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
