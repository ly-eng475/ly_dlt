"""FastAPI 应用工厂与入口模块（园区智营罗盘 ParkOps Agent）。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_auth import router as auth_router
from app.api.routes_health import router as health_router
from app.api.routes_park import router as park_router
from app.core.config import Settings, get_settings
from app.db.seed import seed_database
from app.db.session import create_db_engine, create_session_factory, init_db


def create_app(
    settings: Settings | None = None,
    *,
    database_url: str | None = None,
    init_db_on_startup: bool = True,
) -> FastAPI:
    """构建并配置园区智营罗盘 FastAPI 应用实例。"""
    resolved_settings = settings or get_settings()
    effective_db_url = database_url or resolved_settings.database_url
    engine = create_db_engine(effective_db_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if init_db_on_startup:
            init_db(engine)
            with session_factory() as session:
                seed_database(session)
        yield
        engine.dispose()

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.api_version,
        description="园区智营罗盘（ParkOps Agent）——产业园区 AI 智慧运营与企业服务协同平台后端服务。",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.engine = engine
    application.state.session_factory = session_factory

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(park_router)
    return application


app = create_app()
