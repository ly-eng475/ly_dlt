"""系统健康检查、基础设施探针与平台概览路由。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.infra import InfraHealthResponse, check_all_infra

router = APIRouter(prefix="/api/v1", tags=["系统状态"])


class HealthResponse(BaseModel):
    """后端存活探针响应。"""

    status: Literal["ok"]
    service: str
    park_name: str
    version: str
    llm_mode: Literal["external", "local"]
    timestamp: str


class AgentOverview(BaseModel):
    """核心 Agent 架构摘要。"""

    key: str
    name: str
    role: str
    summary: str
    tool_domains: list[str]
    hitl_gates: list[str]


class McpEndpointOverview(BaseModel):
    """标准 MCP 服务挂载信息。"""

    path: str
    transport: str
    planned_tool_count: int
    status: str


class SystemOverviewResponse(BaseModel):
    """平台概览响应模型。"""

    app_name: str
    park_name: str
    version: str
    llm_mode: Literal["external", "local"]
    llm_engine_label: str
    mcp: McpEndpointOverview
    agents: list[AgentOverview]


def _resolve_settings(request: Request) -> Settings:
    """优先使用挂载在应用状态上的配置对象，便于测试隔离注入。"""
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/health", response_model=HealthResponse, summary="后端服务存活检查")
async def get_health(request: Request) -> HealthResponse:
    """返回后端 API 存活状态与当前推理引擎模式。"""
    settings = _resolve_settings(request)
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        park_name=settings.park_name,
        version=settings.api_version,
        llm_mode=settings.llm_mode,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/health/infra", response_model=InfraHealthResponse, summary="基础设施实时连通探测")
async def get_infra_health(request: Request) -> InfraHealthResponse:
    """并发检测 PostgreSQL、Redis 与 Milvus 的连通性与延迟。"""
    settings = _resolve_settings(request)
    return await check_all_infra(settings)


@router.get("/system/overview", response_model=SystemOverviewResponse, summary="平台架构与核心 Agent 概览")
async def get_system_overview(request: Request) -> SystemOverviewResponse:
    """返回星河智谷产业园平台基础信息、3 核心 Agent 分工与 MCP 端点规划。"""
    settings = _resolve_settings(request)
    engine_label = "外部大模型 API" if settings.llm_mode == "external" else "内置本地引擎"
    return SystemOverviewResponse(
        app_name=settings.app_name,
        park_name=settings.park_name,
        version=settings.api_version,
        llm_mode=settings.llm_mode,
        llm_engine_label=engine_label,
        mcp=McpEndpointOverview(
            path="/mcp",
            transport="Streamable HTTP (FastMCP)",
            planned_tool_count=11,
            status="运行中（11 个工具已注册）",
        ),
        agents=[
            AgentOverview(
                key="LeasingAdvisor",
                name="招商方案 Agent",
                role="招商选址与方案策划",
                summary="解析企业需求画像，协同调用房源筛选、政策 RAG 与财务测算 MCP 工具，输出定制招商入驻方案书。",
                tool_domains=["空间房源工具", "政策 RAG 工具", "测算与合规工具"],
                hitl_gates=["方案书定稿确认"],
            ),
            AgentOverview(
                key="ComplianceReview",
                name="合规风控 Agent",
                role="独立合规审查与红线把关",
                summary="交叉核验业态准入、政策适用楼宇范围与报价底价红线，发现冲突打回修订，越权折扣触发审批主管特批。",
                tool_domains=["测算与合规工具", "政策 RAG 工具"],
                hitl_gates=["超底价特批卡点", "续租优惠审批"],
            ),
            AgentOverview(
                key="TenantOps",
                name="企服运营 Agent",
                role="入驻交付拆单与在园运营",
                summary="承接签约后跨部门入驻工单拆解、在园租户临期/政策/扩租自动巡检预警，以及日常企服工单智能分诊派单。",
                tool_domains=["租户与工单工具", "政策 RAG 工具", "空间房源工具"],
                hitl_gates=["跨部门入驻拆单确认", "续租优惠审批"],
            ),
        ],
    )
