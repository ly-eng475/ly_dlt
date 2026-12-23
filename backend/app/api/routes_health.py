"""系统健康检查、基础设施探针与园区智营罗盘（ParkOps Agent）平台概览路由。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.infra import InfraHealthResponse, check_all_infra

router = APIRouter(prefix="/api/v1", tags=["系统状态"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    park_name: str
    version: str
    llm_mode: Literal["external", "local"]
    timestamp: str


class AgentOverview(BaseModel):
    key: str
    name: str
    role: str
    risk_badge: str
    summary: str
    tools: list[str]
    hitl_gates: list[str]


class McpEndpointOverview(BaseModel):
    path: str
    transport: str
    planned_tool_count: int
    status: str


class SystemOverviewResponse(BaseModel):
    app_name: str
    park_name: str
    version: str
    llm_mode: Literal["external", "local"]
    llm_engine_label: str
    emergency_hotline: str
    mcp: McpEndpointOverview
    agents: list[AgentOverview]


def _resolve_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/health", response_model=HealthResponse, summary="后端服务存活检查")
async def get_health(request: Request) -> HealthResponse:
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
    settings = _resolve_settings(request)
    return await check_all_infra(settings)


@router.get("/system/overview", response_model=SystemOverviewResponse, summary="园区智营罗盘架构与 3 Agent 概览")
async def get_system_overview(request: Request) -> SystemOverviewResponse:
    settings = _resolve_settings(request)
    engine_label = "外部大模型 API" if settings.llm_mode == "external" else "内置本地引擎"
    return SystemOverviewResponse(
        app_name=settings.app_name,
        park_name=settings.park_name,
        version=settings.api_version,
        llm_mode=settings.llm_mode,
        llm_engine_label=engine_label,
        emergency_hotline=settings.emergency_hotline,
        mcp=McpEndpointOverview(
            path="/mcp",
            transport="Streamable HTTP (FastMCP)",
            planned_tool_count=15,
            status="运行中（15 个业务工具已注册）",
        ),
        agents=[
            AgentOverview(
                key="ParkInsightAgent",
                name="经营分析助手",
                role="园区出租率、空置率与企业分布分析",
                risk_badge="纯只读 L0",
                summary="服务园区总经理与运营负责人，实时查询经营 KPI、楼宇空置时长与企业行业/资质分布。",
                tools=[
                    "query_park_kpis",
                    "query_occupancy_statistics",
                    "query_enterprise_distribution",
                ],
                hitl_gates=[],
            ),
            AgentOverview(
                key="AssetDecisionAgent",
                name="招商匹配助手",
                role="空置房源检索、需求匹配与租赁测算",
                risk_badge="4 L0 + 1 L1",
                summary="服务招商团队，完成空房筛查、企业需求打分配对与租赁测算草稿，并在人工确认后创建跟进任务。",
                tools=[
                    "query_vacant_spaces",
                    "query_enterprise_requirements",
                    "match_enterprise_to_space",
                    "calculate_lease_plan",
                    "create_leasing_followup_task",
                ],
                hitl_gates=["L1 招商跟进任务创建确认"],
            ),
            AgentOverview(
                key="EnterpriseServiceAgent",
                name="企业综合服务助手",
                role="政策咨询(RAG)、企服申请与故障报修三合一",
                risk_badge="L0 + L1 + L2",
                summary="统一处理 Policy RAG 政策问答、企业服务申请及故障报修；涵盖身份与物业范围校验、工单预览、提交、派单与关单闭环。",
                tools=[
                    "retrieve_industry_policy",
                    "query_enterprise_profile",
                    "query_ticket_status",
                    "create_service_ticket",
                    "assign_ticket",
                    "update_ticket_status",
                    "close_ticket",
                ],
                hitl_gates=["L1 工单提交确认", "L2 工单派单审批", "L2 工单关闭审批"],
            ),
        ],
    )
