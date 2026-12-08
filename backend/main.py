"""应用工厂：V2 装配（providers/DPAPI、注册表、计量、事件总线、后台 judge）。"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db
from . import memory_service as ms
from .agents import build_chat_graph
from .api import router
from .bus import EventBus
from .config import ModelConfig, default_data_dir
from .errors import ServiceError
from .judge import run_judge
from .providers import ProviderStore
from .registry import Registry
from .usage import Metering


def create_app(data_dir: str | Path | None = None, model_client=None) -> FastAPI:
    data_path = Path(data_dir) if data_dir else default_data_dir()
    data_path.mkdir(parents=True, exist_ok=True)
    db_path = data_path / "agent.db"
    db.init_db(db_path)
    conn = db.connect(db_path)

    store = ProviderStore(data_path)
    if not store.data.get("providers"):
        store.import_env(os.environ)
    store.data.setdefault("review_mode", "auto")
    store.data.setdefault("extraction_mode", "async")

    metering = Metering(conn, store)
    registry = Registry(store, ModelConfig.from_env(), metering)
    bus = EventBus()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from .reports import recover_interrupted_runs
        recover_interrupted_runs(conn)
        yield
        conn.close()

    app = FastAPI(title="安妮 ANNIE · 本地个人 Agent 助手", lifespan=lifespan)
    app.state.data_dir = data_path
    app.state.exports_dir = data_path / "exports"
    app.state.conn = conn
    app.state.store = store
    app.state.registry = registry
    app.state.metering = metering
    app.state.bus = bus

    async def _judge_guard(turn_id: int):
        try:
            await run_judge(app, turn_id)
        except Exception as e:  # 兜底：任何未预期异常都不允许静默卡 judging
            conn.execute("UPDATE turns SET status='failed', updated_at=? WHERE id=?",
                         (ms.now_ms(), turn_id))
            row = conn.execute("SELECT thread_id FROM turns WHERE id=?",
                               (turn_id,)).fetchone()
            if row:
                bus.publish(f"thread-{row['thread_id']}",
                            {"type": "judge_failed", "turn_id": turn_id,
                             "error": {"code": "invalid_output", "message": str(e)}})

    def scheduler(turn_id: int):
        if store.data.get("extraction_mode") == "sync_fallback":
            return _judge_guard(turn_id)  # 同步回滚：回复后内联 judge
        asyncio.create_task(_judge_guard(turn_id))
        return None

    app.state.scheduler = scheduler
    if model_client is not None:
        registry._override = model_client
    get_client = (lambda role: model_client) if model_client is not None \
        else registry.client_for
    app.state.client = get_client("reply")
    app.state.chat_graph = build_chat_graph(conn, get_client, scheduler)

    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.status_code, content={"error": exc.to_dict()})

    app.include_router(router)

    from .reports import ReportManager, router as reports_router
    app.include_router(reports_router)

    from .skills import SkillLoader
    import sys
    skills_root = (Path(sys._MEIPASS) / "skills") if getattr(sys, "frozen", False) \
        else (Path(__file__).resolve().parents[1] / "skills")
    app.state.skills = SkillLoader(skills_root)
    app.state.skills.register_all()
    app.state.report_manager = ReportManager(
        conn, registry, app.state.skills, app.state.exports_dir)
    return app
