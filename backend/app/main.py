"""FastAPI 应用工厂与入口模块（园区智营罗盘 ParkOps Agent 完整装配）。"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import redis
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.agents.checkpointer import create_checkpointer
from app.agents.parkops_graph import ParkOpsRuntime, build_parkops_graph
from app.api.routes_admin_ops import router as admin_ops_router
from app.api.routes_auth import router as auth_router
from app.api.routes_chat import router as chat_router
from app.api.routes_health import router as health_router
from app.api.routes_mcp import router as mcp_router
from app.api.routes_park import router as park_router
from app.api.routes_policies import router as policies_router
from app.core.config import Settings, get_settings
from app.core.observability import install_observability
from app.core.security import get_user_from_token
from app.db.seed import seed_database
from app.db.session import create_db_engine, create_session_factory, init_db
from app.mcp_server.registry import MCPToolRegistry
from app.mcp_server.server import build_mcp_server
from app.mcp_server.tools import ParkToolContext
from app.services.event_bus import WorkflowEventBus
from app.services.llm_client import ParkLLMClient
from app.services.notifier import WebhookNotifier
from app.services.policy_rag import (
    InMemoryHybridVectorStore,
    MilvusHybridVectorStore,
    PolicyRAGService,
)

logger = logging.getLogger(__name__)


class _MCPBearerAuthASGI:
    """为挂载在 /mcp 的 FastMCP 协议端点强制实施 JWT Bearer 鉴权与激活账号校验。"""

    def __init__(self, app: Any, settings: Settings, session_factory: Any) -> None:
        self.app = app
        self.settings = settings
        self.session_factory = session_factory

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in (scope.get("headers") or [])
        }
        auth = headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not token:
            await self._reject(send, 401, "访问 FastMCP /mcp 端点需要有效的 Bearer JWT 令牌")
            return

        try:
            with self.session_factory() as db:
                get_user_from_token(token, self.settings, db)
        except HTTPException as exc:
            await self._reject(send, exc.status_code, str(exc.detail))
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send: Any, status_code: int, detail: str) -> None:
        body = json.dumps({"detail": detail}, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def create_app(
    settings: Settings | None = None,
    *,
    database_url: str | None = None,
    init_db_on_startup: bool = True,
    use_in_memory_vector_store: bool = False,
    enable_redis: bool = True,
    use_memory_checkpointer: bool = False,
) -> FastAPI:
    """构建并配置园区智营罗盘完整 FastAPI 应用（PG + Redis + Milvus 双路 RAG + FastMCP 15 工具 + LangGraph 五步流水线）。"""
    resolved_settings = settings or get_settings()
    resolved_settings.validate_production_security()
    effective_db_url = database_url or resolved_settings.database_url
    engine = create_db_engine(effective_db_url)
    session_factory = create_session_factory(engine)

    vector_store = (
        InMemoryHybridVectorStore()
        if use_in_memory_vector_store
        else MilvusHybridVectorStore(resolved_settings)
    )
    rag_service = PolicyRAGService(resolved_settings, vector_store=vector_store)
    tool_registry = MCPToolRegistry()
    redis_client = (
        redis.Redis.from_url(
            resolved_settings.redis_url,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        if enable_redis
        else None
    )
    tool_context = ParkToolContext(
        settings=resolved_settings,
        session_factory=session_factory,
        rag_service=rag_service,
        registry=tool_registry,
        redis_client=redis_client,
    )
    llm_client = ParkLLMClient(resolved_settings)
    event_bus = WorkflowEventBus(
        session_factory=session_factory,
        redis_url=resolved_settings.redis_url if enable_redis else None,
        enable_redis=enable_redis,
    )
    notifier = WebhookNotifier(resolved_settings)
    runtime_ctx = ParkOpsRuntime(
        tool_ctx=tool_context,
        llm_client=llm_client,
        event_bus=event_bus,
        notifier=notifier,
    )
    checkpointer_bundle = create_checkpointer(
        effective_db_url,
        force_memory=use_memory_checkpointer or not init_db_on_startup,
    )
    parkops_graph = build_parkops_graph(checkpointer_bundle.checkpointer, runtime_ctx)

    mcp_server = build_mcp_server(tool_context)
    mcp_http_app = _MCPBearerAuthASGI(
        mcp_server.streamable_http_app(),
        resolved_settings,
        session_factory,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        checkpointer_bundle.open_and_setup()
        if init_db_on_startup:
            init_db(engine)
            with session_factory() as session:
                if resolved_settings.effective_auto_seed:
                    seed_database(session, scale=resolved_settings.seed_scale)
                try:
                    rag_service.sync_all_policies(session)
                except Exception as exc:
                    logger.warning("启动同步 Milvus Policy RAG 失败: %s", exc)
        async with mcp_server.session_manager.run():
            yield
        event_bus.close()
        checkpointer_bundle.close()
        if redis_client is not None:
            try:
                redis_client.close()
            except Exception:
                pass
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
    application.state.rag_service = rag_service
    application.state.tool_context = tool_context
    application.state.llm_client = llm_client
    application.state.notifier = notifier
    application.state.event_bus = event_bus
    application.state.checkpointer_bundle = checkpointer_bundle
    application.state.parkops_graph = parkops_graph
    application.state.mcp_server = mcp_server

    install_observability(application)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Total-Count", "X-Request-ID"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(park_router)
    application.include_router(admin_ops_router)
    application.include_router(policies_router)
    application.include_router(mcp_router)
    application.include_router(chat_router)
    application.mount("/mcp", mcp_http_app)
    return application


app = create_app()
