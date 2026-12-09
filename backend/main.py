"""应用工厂：V2 装配＋修复文档能力（会话模型/流式轮次/分析任务/独立报告连接）。"""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db
from . import memory_service as ms
from .agents import build_chat_graph
from .api import SETTINGS_DEFAULTS, router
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
    for key, value in SETTINGS_DEFAULTS.items():
        store.data.setdefault(key, value)

    metering = Metering(conn, store)
    registry = Registry(store, ModelConfig.from_env(), metering)
    bus = EventBus()
    judge_tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from .reports import recover_interrupted_runs
        ms.recover_chat_turns(conn)
        recover_interrupted_runs(report_conn)
        try:
            yield
        finally:
            running = list(judge_tasks) + list(app.state.turn_tasks.values()) \
                + list(app.state.analysis_tasks.values())
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            conn.close()
            report_conn.close()

    app = FastAPI(title="安妮 ANNIE · 本地个人 Agent 助手", lifespan=lifespan)
    app.state.data_dir = data_path
    app.state.exports_dir = data_path / "exports"
    app.state.conn = conn
    app.state.store = store
    app.state.registry = registry
    app.state.metering = metering
    app.state.bus = bus
    app.state.active_replies = {}
    app.state.turn_tasks = {}
    app.state.analysis_tasks = {}

    def _judge_failed(turn_id: int, exc: BaseException):
        error = ms.fail_chat_turn(conn, turn_id, exc)
        if error:
            row = conn.execute("SELECT thread_id FROM turns WHERE id=?",
                               (turn_id,)).fetchone()
            bus.publish(f"thread-{row['thread_id']}",
                        {"type": "judge_failed", "turn_id": turn_id, "error": error})

    async def _judge_guard(turn_id: int):
        try:
            await run_judge(app, turn_id)
        except asyncio.CancelledError:
            _judge_failed(turn_id, ServiceError("interrupted", ""))
            raise
        except Exception as exc:
            _judge_failed(turn_id, exc)

    def scheduler(turn_id: int):
        if store.data.get("extraction_mode") == "sync_fallback":
            return _judge_guard(turn_id)
        task = asyncio.create_task(_judge_guard(turn_id))
        judge_tasks.add(task)
        task.add_done_callback(judge_tasks.discard)
        return None

    app.state.scheduler = scheduler
    if model_client is not None:
        registry._override = model_client
    get_client = (lambda role: model_client) if model_client is not None \
        else registry.client_for
    settings_getter = lambda: store.data
    app.state.client = get_client("reply")
    app.state.chat_graph = build_chat_graph(conn, get_client, settings_getter)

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
    skills_root = (Path(sys._MEIPASS) / "skills") if getattr(sys, "frozen", False) \
        else (Path(__file__).resolve().parents[1] / "skills")
    app.state.skills = SkillLoader(skills_root)
    app.state.skills.register_all()
    # 报告运行使用独立 SQLite 连接（避免与同步读接口的并发问题）
    report_conn = db.connect(db_path)
    app.state.report_conn = report_conn
    app.state.report_manager = ReportManager(
        report_conn, registry, app.state.skills, app.state.exports_dir)
    return app
