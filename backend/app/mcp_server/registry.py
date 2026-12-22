"""MCP 工具目录元数据与实时调用指标注册表。"""

from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Any


TOOL_CATALOG: list[dict[str, Any]] = [
    {
        "name": "search_units",
        "domain": "空间房源工具",
        "description": "按面积、层高、承重、行业准入与预算硬约束检索园区可租房源并多维评分。",
        "parameters": {
            "required_area_sqm": "需求面积（㎡）",
            "industry": "企业所属行业",
            "budget_per_sqm": "目标预算单价（元/㎡·月，可选）",
            "min_floor_height_m": "最低层高要求（米，默认 3.5）",
            "min_load_kn": "最低楼板承重要求（kN/㎡，默认 3.0）",
        },
    },
    {
        "name": "get_unit_detail",
        "domain": "空间房源工具",
        "description": "查询指定房源及所属楼宇的配套设施、物业费、底价标准与锁定状态。",
        "parameters": {"unit_id": "房源 ID"},
    },
    {
        "name": "update_unit_lock",
        "domain": "空间房源工具",
        "description": "锁定或释放意向房源状态，结合 Redis 锁避免多单撞房。",
        "parameters": {
            "unit_id": "房源 ID",
            "action": "lock / release / lease",
            "lead_id": "关联招商线索 ID（可选）",
        },
    },
    {
        "name": "search_policies",
        "domain": "政策 RAG 工具",
        "description": "检索 Milvus 政策向量切片并叠加行业/资质/楼宇类型过滤，返回原文条款出处。",
        "parameters": {
            "query": "检索关键词或需求描述",
            "industry": "企业行业（可选）",
            "qualifications": "企业资质列表（可选）",
            "building_type": "楼宇类型（可选）",
            "top_k": "返回条数（默认 4）",
        },
    },
    {
        "name": "estimate_policy_subsidy",
        "domain": "政策 RAG 工具",
        "description": "依据匹配政策条款、承租面积、租金单价与企业资质确定性估算年度补贴金额。",
        "parameters": {
            "policy_codes": "命中的政策编号列表",
            "area_sqm": "租赁面积（㎡）",
            "rent_per_sqm": "月租单价（元/㎡·月）",
            "qualifications": "企业资质列表",
            "headcount": "团队人数（默认 40）",
        },
    },
    {
        "name": "calculate_lease_quote",
        "domain": "测算与合规工具",
        "description": "确定性核算月租、年租、物业费、免租期、押金与扣补贴后净入驻成本。",
        "parameters": {
            "unit_id": "房源 ID",
            "proposed_rent_per_sqm": "拟报单价（可选，默认采用挂牌价 95 折）",
            "free_months": "免租期月数（默认 1）",
            "lease_months": "租期月数（默认 36）",
            "estimated_annual_subsidy_wan": "估算年度政策补贴（万元，默认 0）",
        },
    },
    {
        "name": "check_compliance_rules",
        "domain": "测算与合规工具",
        "description": "核验房源楼宇业态准入、政策适用楼宇一致性与报价底价红线，判定是否触发特批。",
        "parameters": {
            "unit_id": "房源 ID",
            "industry": "企业行业",
            "proposed_rent_per_sqm": "拟报单价（元/㎡·月）",
            "free_months": "免租期月数",
            "policy_codes": "拟纳入方案的政策编号列表",
        },
    },
    {
        "name": "create_onboarding_workorders",
        "domain": "租户与工单工具",
        "description": "按签约方案批量拆建跨部门入驻交付工单（物业验房/IT网络门禁/工商企服/法务签约）及依赖与 SLA。",
        "parameters": {
            "company_name": "入驻企业名称",
            "unit_code": "签约房源编号",
            "lead_id": "招商线索 ID（可选）",
            "tenant_id": "租户档案 ID（可选）",
        },
    },
    {
        "name": "scan_tenant_alerts",
        "domain": "租户与工单工具",
        "description": "带 Redis 分布锁扫描在园企业合同临期（<=90天）、政策申报机会与扩租信号并入库预警。",
        "parameters": {"expiring_days_threshold": "临期预警阈值天数（默认 90）"},
    },
    {
        "name": "dispatch_service_ticket",
        "domain": "租户与工单工具",
        "description": "智能分类在园企业日常企服诉求、匹配政策/SOP、设定优先级与 SLA 并派发至责任部门。",
        "parameters": {
            "tenant_id": "在园租户 ID",
            "title": "诉求标题",
            "description": "诉求详情描述",
        },
    },
    {
        "name": "get_tenant_profile",
        "domain": "租户与工单工具",
        "description": "查询在园企业完整档案、承租房源、剩余租期天数、历史预警与工单记录。",
        "parameters": {"tenant_id": "租户 ID"},
    },
]


class MCPToolRegistry:
    """线程安全的 MCP 工具调用计数器与延迟统计表。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self._stats: dict[str, dict[str, Any]] = {
            item["name"]: {
                "call_count": 0,
                "total_latency_ms": 0.0,
                "last_called_at": None,
            }
            for item in TOOL_CATALOG
        }

    def record_call(self, tool_name: str, latency_ms: float) -> None:
        with self._lock:
            stat = self._stats.setdefault(
                tool_name,
                {"call_count": 0, "total_latency_ms": 0.0, "last_called_at": None},
            )
            stat["call_count"] += 1
            stat["total_latency_ms"] += latency_ms
            stat["last_called_at"] = datetime.now(timezone.utc).isoformat()

    def list_tools(self) -> list[dict[str, Any]]:
        with self._lock:
            result: list[dict[str, Any]] = []
            for meta in TOOL_CATALOG:
                stat = self._stats.get(meta["name"], {})
                calls = int(stat.get("call_count", 0))
                total_ms = float(stat.get("total_latency_ms", 0.0))
                result.append(
                    {
                        **meta,
                        "call_count": calls,
                        "avg_latency_ms": round(total_ms / calls, 2) if calls else 0.0,
                        "last_called_at": stat.get("last_called_at"),
                    }
                )
            return result
