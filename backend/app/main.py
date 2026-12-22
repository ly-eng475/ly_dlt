"""FastAPI 应用工厂与入口模块（集成数据库、Milvus 政策 RAG、FastMCP、LangGraph 3 Agent 与巡检调度）。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.checkpointer import create_checkpointer
from app.agents.leasing_graph import AgentRuntimeContext, build_leasing_graph
from app.agents.tenant_ops_graph import build_renewal_graph
from app.api.routes_auth import router as auth_router
from app.api.routes_health import router as health_router
from app.api.routes_mcp import router as mcp_router
from app.api.routes_ops import router as ops_router
from app.api.routes_park import router as park_router
from app.api.routes_policies import router as policies_router
from app.api.routes_workflows import router as workflows_router
from app.core.config import Settings, get_settings
from app.db.seed import seed_database
from app.db.session import create_db_engine, create_session_factory, init_db
from app.mcp_server.registry import MCPToolRegistry
from app.mcp_server.server import build_mcp_server
from app.mcp_server.tools import ParkToolContext, tool_scan_tenant_alerts
from app.services.event_bus import WorkflowEventBus
from app.services.llm_client import ParkLLMClient
from app.services.policy_rag import (
    InMemoryPolicyVectorStore,
    MilvusPolicyVectorStore,
    PolicyRAGService,
)
from app.services.scheduler import TenantInspectionScheduler

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    database_url: str | None = None,
    init_db_on_startup: bool = True,
    use_in_memory_vector_store: bool = False,
    enable_redis: bool = True,
    use_memory_checkpointer: bool = False,
    enable_scheduler: bool = True,
) -> FastAPI:
    """构建并配置 FastAPI 应用实例，挂载 `/mcp`、3 Agent 工作流及租户巡检调度器。"""
    resolved_settings = settings or get_settings()
    effective_db_url = database_url or resolved_settings.database_url
    engine = create_db_engine(effective_db_url)
    session_factory = create_session_factory(engine)

    vector_store = (
        InMemoryPolicyVectorStore()
        if use_in_memory_vector_store
        else MilvusPolicyVectorStore(resolved_settings)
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
    runtime_ctx = AgentRuntimeContext(
        tool_ctx=tool_context,
        llm_client=llm_client,
        event_bus=event_bus,
    )

    checkpointer_bundle = create_checkpointer(
        effective_db_url,
        force_memory=use_memory_checkpointer or not init_db_on_startup,
    )
    leasing_graph = build_leasing_graph(checkpointer_bundle.checkpointer, runtime_ctx)
    renewal_graph = build_renewal_graph(checkpointer_bundle.checkpointer, runtime_ctx)
    scheduler = TenantInspectionScheduler(tool_context, interval_seconds=1800)

    mcp_server = build_mcp_server(tool_context)
    mcp_http_app = mcp_server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if init_db_on_startup:
            init_db(engine)
            with session_factory() as session:
                seed_database(session)
                try:
                    rag_service.sync_all_policies(session)
                except Exception as exc:
                    logger.warning("启动阶段同步政策向量库失败: %s", exc)
            if enable_scheduler:
                try:
                    tool_scan_tenant_alerts(tool_context, expiring_days_threshold=90)
                except Exception as exc:
                    logger.warning("启动阶段首次租户巡检跳过: %s", exc)
                scheduler.start()
        async with mcp_server.session_manager.run():
            yield
        if enable_scheduler:
            await scheduler.stop()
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
        description="星河智谷产业园招商转化、入驻交付与在园企服多 Agent 智能工作台后端服务。",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.rag_service = rag_service
    application.state.tool_context = tool_context
    application.state.llm_client = llm_client
    application.state.event_bus = event_bus
    application.state.runtime_ctx = runtime_ctx
    application.state.checkpointer_bundle = checkpointer_bundle
    application.state.leasing_graph = leasing_graph
    application.state.renewal_graph = renewal_graph
    application.state.mcp_server = mcp_server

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
    application.include_router(policies_router)
    application.include_router(mcp_router)
    application.include_router(workflows_router)
    application.include_router(ops_router)
    application.mount("/mcp", mcp_http_app)
    return application


app = create_app()
