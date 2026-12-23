"""基于官方 MCP Python SDK (FastMCP) 的 15 工具标准服务端（挂载 /mcp 并支持独立进程启动）。"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server.tools import ParkToolContext, invoke_tool


def build_mcp_server(ctx: ParkToolContext) -> FastMCP:
    """构建并注册园区智营罗盘全部 15 个标准业务工具的 FastMCP 服务实例。"""
    mcp = FastMCP(
        name="parkops-mcp",
        instructions="园区智营罗盘（ParkOps Agent）15 个标准业务工具（经营分析 / 招商决策 / Policy RAG / 统一工单）。",
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    # ===== Agent 1: ParkInsightAgent（3 个 L0） =====
    @mcp.tool(name="query_park_kpis", description="查询园区整体出租率、空置率、在园企业数与月度营收概览")
    def query_park_kpis(include_building_breakdown: bool = True) -> dict[str, Any]:
        return invoke_tool(ctx, "query_park_kpis", {"include_building_breakdown": include_building_breakdown})

    @mcp.tool(name="query_occupancy_statistics", description="按楼宇统计出租率、空置面积及空置超过指定天数的空间")
    def query_occupancy_statistics(
        building_code: str | None = None,
        min_vacant_days: int = 0,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "query_occupancy_statistics",
            {"building_code": building_code, "min_vacant_days": min_vacant_days},
        )

    @mcp.tool(name="query_enterprise_distribution", description="统计在园企业行业分布、资质结构与营收纳税")
    def query_enterprise_distribution(industry: str | None = None) -> dict[str, Any]:
        return invoke_tool(ctx, "query_enterprise_distribution", {"industry": industry})

    # ===== Agent 2: AssetDecisionAgent（4 个 L0 + 1 个 L1） =====
    @mcp.tool(name="query_vacant_spaces", description="按楼宇类型、行业准入、面积与空置天数筛选空置房源")
    def query_vacant_spaces(
        building_type: str | None = None,
        industry: str | None = None,
        min_area_sqm: float = 0.0,
        max_area_sqm: float | None = None,
        min_vacant_days: int = 0,
        max_budget_per_sqm: float | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "query_vacant_spaces",
            {
                "building_type": building_type,
                "industry": industry,
                "min_area_sqm": min_area_sqm,
                "max_area_sqm": max_area_sqm,
                "min_vacant_days": min_vacant_days,
                "max_budget_per_sqm": max_budget_per_sqm,
            },
        )

    @mcp.tool(name="query_enterprise_requirements", description="查询潜在入驻及扩租企业的招商需求线索")
    def query_enterprise_requirements(
        company_keyword: str | None = None,
        industry: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "query_enterprise_requirements",
            {"company_keyword": company_keyword, "industry": industry, "status": status},
        )

    @mcp.tool(name="match_enterprise_to_space", description="企业需求与空置房源智能匹配打分")
    def match_enterprise_to_space(
        company_name: str,
        required_area_sqm: float | None = None,
        budget_per_sqm: float | None = None,
        industry: str | None = None,
        min_vacant_days: int = 0,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "match_enterprise_to_space",
            {
                "company_name": company_name,
                "required_area_sqm": required_area_sqm,
                "budget_per_sqm": budget_per_sqm,
                "industry": industry,
                "min_vacant_days": min_vacant_days,
            },
        )

    @mcp.tool(name="calculate_lease_plan", description="测算多年度租赁方案草稿（含免租期、押金与补贴后净成本）")
    def calculate_lease_plan(
        unit_code: str,
        proposed_rent_per_sqm: float | None = None,
        lease_months: int = 36,
        free_months: int = 1,
        apply_subsidy_estimate: bool = True,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "calculate_lease_plan",
            {
                "unit_code": unit_code,
                "proposed_rent_per_sqm": proposed_rent_per_sqm,
                "lease_months": lease_months,
                "free_months": free_months,
                "apply_subsidy_estimate": apply_subsidy_estimate,
            },
        )

    @mcp.tool(name="create_leasing_followup_task", description="【L1 写操作】创建正式招商带看或回访跟进任务")
    def create_leasing_followup_task(
        company_name: str,
        unit_code: str,
        followup_time: str,
        proposed_rent_per_sqm: float,
        assignee_name: str = "陈明远",
        lease_months: int = 36,
        free_months: int = 1,
        notes: str = "",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "create_leasing_followup_task",
            {
                "company_name": company_name,
                "unit_code": unit_code,
                "followup_time": followup_time,
                "assignee_name": assignee_name,
                "proposed_rent_per_sqm": proposed_rent_per_sqm,
                "lease_months": lease_months,
                "free_months": free_months,
                "notes": notes,
                "idempotency_key": idempotency_key,
            },
        )

    # ===== Agent 3: EnterpriseServiceAgent（3 个 L0 + 4 个写工具） =====
    @mcp.tool(name="retrieve_industry_policy", description="Policy RAG 双路混合检索有效产业政策与服务规范（带出处引用）")
    def retrieve_industry_policy(
        query: str,
        industry: str | None = None,
        doc_type: str | None = None,
        top_k: int = 4,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "retrieve_industry_policy",
            {"query": query, "industry": industry, "doc_type": doc_type, "top_k": top_k},
        )

    @mcp.tool(name="query_enterprise_profile", description="查询在园企业档案、承租单元与物业维保边界")
    def query_enterprise_profile(
        company_name: str | None = None,
        unit_code: str | None = None,
        enterprise_id: int | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "query_enterprise_profile",
            {"company_name": company_name, "unit_code": unit_code, "enterprise_id": enterprise_id},
        )

    @mcp.tool(name="query_ticket_status", description="查询统一企业服务工单进度与派单状态")
    def query_ticket_status(
        ticket_no: str | None = None,
        company_name: str | None = None,
        ticket_type: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "query_ticket_status",
            {
                "ticket_no": ticket_no,
                "company_name": company_name,
                "ticket_type": ticket_type,
                "status": status,
            },
        )

    @mcp.tool(name="create_service_ticket", description="【L1 写操作】提交统一服务工单（政策申请/企服诉求/故障报修）")
    def create_service_ticket(
        ticket_type: str,
        company_name: str,
        title: str,
        description: str,
        unit_code: str = "",
        category: str = "综合服务",
        priority: str = "medium",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "create_service_ticket",
            {
                "ticket_type": ticket_type,
                "company_name": company_name,
                "unit_code": unit_code,
                "category": category,
                "title": title,
                "description": description,
                "priority": priority,
                "idempotency_key": idempotency_key,
            },
        )

    @mcp.tool(name="assign_ticket", description="【L2 写操作】将 open 状态工单派发给指定物业/企服班组")
    def assign_ticket(
        ticket_no: str,
        assignee_name: str,
        assignee_group: str = "暖通空调组",
        dispatch_note: str = "",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "assign_ticket",
            {
                "ticket_no": ticket_no,
                "assignee_name": assignee_name,
                "assignee_group": assignee_group,
                "dispatch_note": dispatch_note,
                "idempotency_key": idempotency_key,
            },
        )

    @mcp.tool(name="update_ticket_status", description="【L2 状态机受控】按合法状态机推进已派工单进度")
    def update_ticket_status(
        ticket_no: str,
        new_status: str,
        resolution_summary: str = "",
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "update_ticket_status",
            {
                "ticket_no": ticket_no,
                "new_status": new_status,
                "resolution_summary": resolution_summary,
            },
        )

    @mcp.tool(name="close_ticket", description="【L2 写操作】核验已解决状态后正式关单结案")
    def close_ticket(
        ticket_no: str,
        closing_note: str = "已完成处置回访，准予关单。",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return invoke_tool(
            ctx,
            "close_ticket",
            {
                "ticket_no": ticket_no,
                "closing_note": closing_note,
                "idempotency_key": idempotency_key,
            },
        )

    return mcp


def main() -> None:
    """独立进程运行 ParkOps FastMCP 服务端入口。"""
    import redis

    from app.core.config import get_settings
    from app.db.seed import seed_database
    from app.db.session import create_db_engine, create_session_factory, init_db
    from app.mcp_server.registry import MCPToolRegistry
    from app.services.policy_rag import PolicyRAGService

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as db:
        seed_database(db)
        rag_service = PolicyRAGService(settings)
        rag_service.sync_all_policies(db)
    redis_client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
    ctx = ParkToolContext(
        settings=settings,
        session_factory=session_factory,
        rag_service=rag_service,
        registry=MCPToolRegistry(),
        redis_client=redis_client,
    )
    build_mcp_server(ctx).run(transport="streamable-http")


if __name__ == "__main__":
    main()
