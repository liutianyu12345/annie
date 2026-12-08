"""应用工厂：初始化数据库、模型客户端、LangGraph 编排与 Skills。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db
from .agents import build_chat_graph
from .api import router
from .config import ModelConfig, default_data_dir
from .errors import ServiceError
from .llm import ModelClient


def create_app(data_dir: str | Path | None = None, model_client=None) -> FastAPI:
    data_path = Path(data_dir) if data_dir else default_data_dir()
    data_path.mkdir(parents=True, exist_ok=True)
    db_path = data_path / "agent.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    client = model_client if model_client is not None else ModelClient(ModelConfig.from_env())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 阶段三接入报告运行后，这里恢复中断的运行
        from .reports import recover_interrupted_runs
        recover_interrupted_runs(conn)
        yield
        conn.close()

    app = FastAPI(title="Continuum · 本地个人 Agent 助手", lifespan=lifespan)
    app.state.data_dir = data_path
    app.state.exports_dir = data_path / "exports"
    app.state.conn = conn
    app.state.client = client
    app.state.chat_graph = build_chat_graph(conn, client)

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
    app.state.skills = SkillLoader(Path(__file__).resolve().parents[1] / "skills")
    app.state.skills.register_all()
    app.state.report_manager = ReportManager(
        conn, client, app.state.skills, app.state.exports_dir)
    return app
