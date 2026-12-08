"""python -m backend 启动本地后端（仅绑定回环地址）。"""
from __future__ import annotations

import os

import uvicorn

from .main import create_app


def main():
    port = int(os.environ.get("PERSONAL_AGENT_PORT", "8765"))
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
