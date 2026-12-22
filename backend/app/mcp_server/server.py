"""基于官方 MCP Python SDK (FastMCP) 的标准园区 MCP 工具服务端。

支持两种运行方式：
1. 通过 FastAPI 挂载于 `/mcp`（Streamable HTTP，共享主应用数据库连接与政策 RAG）；
2. 独立进程启动：`python -m app.mcp_server.server`（供外部 MCP 客户端直接连接）。
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server.tools import (
    ParkToolContext,
    tool_calculate_lease_quote,
    tool_check_compliance_rules,
    tool_create_onboarding_workorders,
    tool_dispatch_service_ticket,
    tool_estimate_policy_subsidy,
    tool_get_tenant_profile,
    tool_get_unit_detail,
    tool_scan_tenant_alerts,
    tool_search_policies,
    tool_search_units,
    tool_update_unit_lock,
)


def build_mcp_server(ctx: ParkToolContext) -> FastMCP:
    """构建并注册全部 11 个标准园区业务工具的 FastMCP 实例。"""
    mcp = FastMCP(
        name="xinghe-park-mcp",
        instructions="星河智谷产业园招商与企业服务标准 MCP 工具集（空间房源、政策RAG、财务合规、租户工单）。",
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool(name="search_units", description="按面积、层高、承重、业态准入与预算筛选园区可租房源并评分")
    def search_units(
        required_area_sqm: float,
        industry: str,
        budget_per_sqm: float | None = None,
        min_floor_height_m: float = 3.5,
        min_load_kn: float = 3.0,
    ) -> dict[str, Any]:
        return tool_search_units(
            ctx,
            required_area_sqm=required_area_sqm,
            industry=industry,
            budget_per_sqm=budget_per_sqm,
            min_floor_height_m=min_floor_height_m,
            min_load_kn=min_load_kn,
        )

    @mcp.tool(name="get_unit_detail", description="查询指定房源与所属楼宇配套、物业费及底价信息")
    def get_unit_detail(unit_id: int) -> dict[str, Any]:
        return tool_get_unit_detail(ctx, unit_id=unit_id)

    @mcp.tool(name="update_unit_lock", description="锁定、释放或标记房源为已租状态")
    def update_unit_lock(
        unit_id: int,
        action: str = "lock",
        lead_id: int | None = None,
    ) -> dict[str, Any]:
        return tool_update_unit_lock(ctx, unit_id=unit_id, action=action, lead_id=lead_id)

    @mcp.tool(name="search_policies", description="混合检索 Milvus 产业政策库并返回带原文出处的条款片段")
    def search_policies(
        query: str,
        industry: str | None = None,
        qualifications: list[str] | None = None,
        building_type: str | None = None,
        top_k: int = 4,
    ) -> dict[str, Any]:
        return tool_search_policies(
            ctx,
            query=query,
            industry=industry,
            qualifications=qualifications,
            building_type=building_type,
            top_k=top_k,
        )

    @mcp.tool(name="estimate_policy_subsidy", description="依据命中政策条款确定性估算企业年度可享补贴额")
    def estimate_policy_subsidy(
        policy_codes: list[str],
        area_sqm: float,
        rent_per_sqm: float,
        qualifications: list[str] | None = None,
        headcount: int = 40,
    ) -> dict[str, Any]:
        return tool_estimate_policy_subsidy(
            ctx,
            policy_codes=policy_codes,
            area_sqm=area_sqm,
            rent_per_sqm=rent_per_sqm,
            qualifications=qualifications,
            headcount=headcount,
        )

    @mcp.tool(name="calculate_lease_quote", description="确定性测算租金、物业费、免租期、押金与扣补贴净成本")
    def calculate_lease_quote(
        unit_id: int,
        proposed_rent_per_sqm: float | None = None,
        free_months: int = 1,
        lease_months: int = 36,
        estimated_annual_subsidy_wan: float = 0.0,
    ) -> dict[str, Any]:
        return tool_calculate_lease_quote(
            ctx,
            unit_id=unit_id,
            proposed_rent_per_sqm=proposed_rent_per_sqm,
            free_months=free_months,
            lease_months=lease_months,
            estimated_annual_subsidy_wan=estimated_annual_subsidy_wan,
        )

    @mcp.tool(name="check_compliance_rules", description="核验业态准入、政策适用楼宇一致性及报价底价红线")
    def check_compliance_rules(
        unit_id: int,
        industry: str,
        proposed_rent_per_sqm: float,
        free_months: int = 1,
        policy_codes: list[str] | None = None,
    ) -> dict[str, Any]:
        return tool_check_compliance_rules(
            ctx,
            unit_id=unit_id,
            industry=industry,
            proposed_rent_per_sqm=proposed_rent_per_sqm,
            free_months=free_months,
            policy_codes=policy_codes,
        )

    @mcp.tool(name="create_onboarding_workorders", description="批量拆建跨部门入驻交付工单与前后置依赖")
    def create_onboarding_workorders(
        company_name: str,
        unit_code: str,
        lead_id: int | None = None,
        tenant_id: int | None = None,
    ) -> dict[str, Any]:
        return tool_create_onboarding_workorders(
            ctx,
            company_name=company_name,
            unit_code=unit_code,
            lead_id=lead_id,
            tenant_id=tenant_id,
        )

    @mcp.tool(name="scan_tenant_alerts", description="扫描在园企业合同临期、扩租信号与政策申报机会预警")
    def scan_tenant_alerts(expiring_days_threshold: int = 90) -> dict[str, Any]:
        return tool_scan_tenant_alerts(ctx, expiring_days_threshold=expiring_days_threshold)

    @mcp.tool(name="dispatch_service_ticket", description="对在园企业日常企服诉求智能分类、匹配 SOP 并派发工单")
    def dispatch_service_ticket(tenant_id: int, title: str, description: str) -> dict[str, Any]:
        return tool_dispatch_service_ticket(
            ctx,
            tenant_id=tenant_id,
            title=title,
            description=description,
        )

    @mcp.tool(name="get_tenant_profile", description="查询在园企业完整档案、承租房源、剩余租期与历史工单")
    def get_tenant_profile(tenant_id: int) -> dict[str, Any]:
        return tool_get_tenant_profile(ctx, tenant_id=tenant_id)

    return mcp


def main() -> None:
    """独立进程运行 FastMCP 服务端入口。"""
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
    with session_factory() as db:
        rag_service.sync_all_policies(db)
    redis_client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
    ctx = ParkToolContext(
        settings=settings,
        session_factory=session_factory,
        rag_service=rag_service,
        registry=MCPToolRegistry(),
        redis_client=redis_client,
    )
    server = build_mcp_server(ctx)
    server.run(transport="streamable-http")


if __name__ == "__main__":
    main()
