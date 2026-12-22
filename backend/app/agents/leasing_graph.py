"""基于 LangGraph StateGraph 的 3 核心 Agent 招商转化与入驻拆单工作流。

核心 Agent 节点与 HITL 卡点：
1. `leasing_advisor`（招商方案 Agent）：调用空间、政策 RAG、补贴与报价 MCP 工具生成《定制招商入驻方案书》
2. `compliance_review`（合规风控 Agent）：调用合规校验 MCP 工具核验准入、政策适用楼宇与底价红线
   - 存在政策冲突自动回退 `leasing_advisor` 修订（最多 1 轮）
   - 触发超底价红线 -> `discount_approval_gate`（HITL 卡点 1，需审批主管 `approval_director`）
3. `proposal_confirm_gate`（HITL 卡点 2，需招商专员 `leasing_manager` 审阅定稿）
4. `onboarding_confirm_gate`（HITL 卡点 3，需企服专员 `service_specialist` 确认入驻拆单草案）
5. `tenant_ops`（企服运营 Agent）：锁定房源、建立入驻企业档案并批量拆建 4 张跨部门交付工单
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from app.db.models import Lead, Tenant
from app.mcp_server.tools import ParkToolContext, invoke_tool
from app.services.event_bus import WorkflowEventBus
from app.services.llm_client import ParkLLMClient


class LeasingGraphState(TypedDict, total=False):
    thread_id: str
    lead_id: int
    requested_unit_id: int | None
    requested_rent_per_sqm: float | None
    requested_free_months: int
    lead: dict[str, Any]
    unit_candidates: list[dict[str, Any]]
    selected_unit: dict[str, Any]
    matched_policies: list[dict[str, Any]]
    excluded_policy_codes: list[str]
    subsidy_estimate: dict[str, Any]
    quote: dict[str, Any]
    proposal_markdown: str
    compliance_result: dict[str, Any]
    compliance_summary: str
    revision_count: int
    discount_decision: dict[str, Any]
    proposal_decision: dict[str, Any]
    onboarding_decision: dict[str, Any]
    onboarding_draft: list[dict[str, Any]]
    onboarding_workorders: list[dict[str, Any]]
    created_tenant_id: int | None
    final_status: str
    current_node: str


@dataclass
class AgentRuntimeContext:
    """多 Agent 工作流运行时共享依赖。"""

    tool_ctx: ParkToolContext
    llm_client: ParkLLMClient
    event_bus: WorkflowEventBus


def _call_mcp_with_trace(
    rt: AgentRuntimeContext,
    thread_id: str,
    agent_key: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    rt.event_bus.emit(
        thread_id,
        "mcp_tool_call",
        agent_key,
        f"调用 MCP 工具 {tool_name}",
        {"tool_name": tool_name, "arguments": arguments},
    )
    start = time.perf_counter()
    result = invoke_tool(rt.tool_ctx, tool_name, arguments)
    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    rt.event_bus.emit(
        thread_id,
        "mcp_tool_result",
        agent_key,
        f"MCP 工具 {tool_name} 返回完成（{latency_ms} ms）",
        {"tool_name": tool_name, "latency_ms": latency_ms, "result": result},
    )
    return result


def build_leasing_graph(checkpointer: Any, rt: AgentRuntimeContext) -> Any:
    """构建并编译招商转化 + 入驻拆单 LangGraph 状态图。"""

    def leasing_advisor_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        lead_id = state["lead_id"]
        revision_count = int(state.get("revision_count", 0))
        excluded_codes = set(state.get("excluded_policy_codes") or [])

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "LeasingAdvisor",
            "招商方案 Agent 启动：解析企业画像并协同 MCP 工具制定入驻方案"
            if revision_count == 0
            else f"招商方案 Agent 第 {revision_count} 轮修订：剔除冲突政策并重新核算报价",
            {"revision_count": revision_count},
        )

        with rt.tool_ctx.session_factory() as db:
            lead_obj = db.get(Lead, lead_id)
            if lead_obj is None:
                raise ValueError(f"招商线索 ID={lead_id} 不存在")
            lead_data = {
                "id": lead_obj.id,
                "company_name": lead_obj.company_name,
                "industry": lead_obj.industry,
                "contact_name": lead_obj.contact_name,
                "contact_phone": lead_obj.contact_phone,
                "required_area_sqm": lead_obj.required_area_sqm,
                "budget_per_sqm": lead_obj.budget_per_sqm,
                "min_floor_height_m": lead_obj.min_floor_height_m,
                "min_load_kn": lead_obj.min_load_kn,
                "qualifications": lead_obj.qualifications or [],
                "headcount": lead_obj.headcount,
                "expected_move_in_date": str(lead_obj.expected_move_in_date),
                "special_requirements": lead_obj.special_requirements,
            }

        # 1. 房源检索或指定房源查询
        requested_unit_id = state.get("requested_unit_id")
        candidates: list[dict[str, Any]] = state.get("unit_candidates") or []
        selected_unit: dict[str, Any] | None = state.get("selected_unit")

        if selected_unit is None:
            if requested_unit_id:
                detail = _call_mcp_with_trace(
                    rt, thread_id, "LeasingAdvisor", "get_unit_detail", {"unit_id": requested_unit_id}
                )
                if detail.get("found"):
                    selected_unit = {
                        "unit_id": detail["unit_id"],
                        "unit_code": detail["unit_code"],
                        "building_code": detail["building"]["code"],
                        "building_name": detail["building"]["name"],
                        "building_type": detail["building"]["building_type"],
                        "area_sqm": detail["area_sqm"],
                        "floor_height_m": detail["floor_height_m"],
                        "load_kn": detail["load_kn"],
                        "list_rent_per_sqm": detail["list_rent_per_sqm"],
                        "floor_rent_per_sqm": detail["floor_rent_per_sqm"],
                        "property_fee_per_sqm": detail["building"]["property_fee_per_sqm"],
                        "match_score": 95.0,
                        "reasons": ["按招商专员指定目标房源进行专项测算"],
                    }
                    candidates = [selected_unit]
            if selected_unit is None:
                unit_res = _call_mcp_with_trace(
                    rt,
                    thread_id,
                    "LeasingAdvisor",
                    "search_units",
                    {
                        "required_area_sqm": lead_data["required_area_sqm"],
                        "industry": lead_data["industry"],
                        "budget_per_sqm": lead_data["budget_per_sqm"],
                        "min_floor_height_m": lead_data["min_floor_height_m"],
                        "min_load_kn": lead_data["min_load_kn"],
                    },
                )
                candidates = unit_res.get("candidates", [])
                if not candidates:
                    raise ValueError("当前无满足层高、承重与面积硬约束的可租房源")
                selected_unit = candidates[0]

        # 2. 政策 RAG 检索
        policy_query = (
            f"{lead_data['industry']} {' '.join(lead_data['qualifications'])} "
            f"{selected_unit['building_type']} 租金补贴 落户 人才 税收"
        )
        policy_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "LeasingAdvisor",
            "search_policies",
            {
                "query": policy_query,
                "industry": lead_data["industry"],
                "qualifications": lead_data["qualifications"],
                "building_type": selected_unit["building_type"],
                "top_k": 4,
            },
        )
        matched_policies = [
            p
            for p in policy_res.get("policies", [])
            if p["policy_code"] not in excluded_codes
        ]

        # 3. 确定性政策补贴估算
        proposed_rent = (
            state["requested_rent_per_sqm"]
            if state.get("requested_rent_per_sqm") is not None
            else lead_data["budget_per_sqm"]
        )
        free_months = int(state.get("requested_free_months", 1))
        subsidy_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "LeasingAdvisor",
            "estimate_policy_subsidy",
            {
                "policy_codes": [p["policy_code"] for p in matched_policies],
                "area_sqm": selected_unit["area_sqm"],
                "rent_per_sqm": proposed_rent,
                "qualifications": lead_data["qualifications"],
                "headcount": lead_data["headcount"],
            },
        )

        # 4. 确定性报价与净成本测算
        quote_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "LeasingAdvisor",
            "calculate_lease_quote",
            {
                "unit_id": selected_unit["unit_id"],
                "proposed_rent_per_sqm": proposed_rent,
                "free_months": free_months,
                "lease_months": 36,
                "estimated_annual_subsidy_wan": subsidy_res.get("total_estimated_subsidy_wan", 0.0),
            },
        )

        # 5. 生成《定制招商入驻方案书》
        with rt.tool_ctx.session_factory() as db:
            proposal_md = rt.llm_client.generate_leasing_proposal(
                lead=lead_data,
                selected_unit=selected_unit,
                policies=matched_policies,
                subsidy=subsidy_res,
                quote=quote_res,
                db=db,
            )

        rt.event_bus.emit(
            thread_id,
            "agent_finish",
            "LeasingAdvisor",
            f"招商方案 Agent 完成：推荐 {selected_unit['unit_code']}，估算补贴 "
            f"{subsidy_res.get('total_estimated_subsidy_wan', 0.0):.2f} 万元，首年净成本 "
            f"{quote_res['first_year_net_wan']:.2f} 万元",
            {
                "unit_code": selected_unit["unit_code"],
                "proposed_rent_per_sqm": quote_res["proposed_rent_per_sqm"],
                "first_year_net_wan": quote_res["first_year_net_wan"],
            },
        )

        return {
            "lead": lead_data,
            "unit_candidates": candidates,
            "selected_unit": selected_unit,
            "matched_policies": matched_policies,
            "subsidy_estimate": subsidy_res,
            "quote": quote_res,
            "proposal_markdown": proposal_md,
            "current_node": "leasing_advisor",
        }

    def compliance_review_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        selected_unit = state["selected_unit"]
        lead_data = state["lead"]
        quote = state["quote"]
        policies = state.get("matched_policies") or []
        revision_count = int(state.get("revision_count", 0))

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "ComplianceReview",
            "合规风控 Agent 启动：独立核验业态准入、政策适用楼宇与底价红线",
            {"unit_code": selected_unit["unit_code"]},
        )

        compliance = _call_mcp_with_trace(
            rt,
            thread_id,
            "ComplianceReview",
            "check_compliance_rules",
            {
                "unit_id": selected_unit["unit_id"],
                "industry": lead_data["industry"],
                "proposed_rent_per_sqm": quote["proposed_rent_per_sqm"],
                "free_months": quote["free_months"],
                "policy_codes": [p["policy_code"] for p in policies],
            },
        )
        summary = rt.llm_client.generate_compliance_summary(compliance)

        incompatible = compliance.get("incompatible_policies") or []
        next_excluded = list(set(state.get("excluded_policy_codes") or []).union(incompatible))
        next_rev = revision_count + 1 if (incompatible and revision_count < 1) else revision_count

        # 将最新合规审查意见同步回方案书
        with rt.tool_ctx.session_factory() as db:
            proposal_md = rt.llm_client.generate_leasing_proposal(
                lead=lead_data,
                selected_unit=selected_unit,
                policies=policies,
                subsidy=state["subsidy_estimate"],
                quote=quote,
                compliance_note=summary,
                db=db,
            )

        rt.event_bus.emit(
            thread_id,
            "agent_finish",
            "ComplianceReview",
            summary,
            {
                "passed": compliance["passed"],
                "requires_director_approval": compliance["requires_director_approval"],
                "issues": compliance.get("issues", []),
            },
        )

        return {
            "compliance_result": compliance,
            "compliance_summary": summary,
            "excluded_policy_codes": next_excluded,
            "revision_count": next_rev,
            "proposal_markdown": proposal_md,
            "current_node": "compliance_review",
        }

    def route_after_compliance(
        state: LeasingGraphState,
    ) -> Literal["leasing_advisor", "discount_approval_gate", "proposal_confirm_gate"]:
        compliance = state["compliance_result"]
        incompatible = compliance.get("incompatible_policies") or []
        if incompatible and int(state.get("revision_count", 0)) == 1:
            return "leasing_advisor"
        if compliance.get("requires_director_approval"):
            return "discount_approval_gate"
        return "proposal_confirm_gate"

    def discount_approval_gate_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        compliance = state["compliance_result"]
        quote = state["quote"]

        gate_payload = {
            "gate": "discount_approval",
            "gate_label": "超底价 / 合规风控特批",
            "required_role": "approval_director",
            "company_name": state["lead"]["company_name"],
            "unit_code": state["selected_unit"]["unit_code"],
            "proposed_rent_per_sqm": quote["proposed_rent_per_sqm"],
            "floor_rent_per_sqm": quote["floor_rent_per_sqm"],
            "free_months": quote["free_months"],
            "issues": compliance.get("issues", []),
            "warnings": compliance.get("warnings", []),
            "summary": state["compliance_summary"],
        }
        decision = interrupt(gate_payload)

        rt.event_bus.emit(
            thread_id,
            "hitl_resumed",
            "ComplianceReview",
            f"审批主管完成特批裁决：{decision.get('decision')}",
            {"gate": "discount_approval", "decision": decision},
        )

        if decision.get("decision") == "reject":
            return {
                "discount_decision": decision,
                "final_status": "rejected",
                "current_node": "discount_approval_gate",
            }

        # 如审批主管调整了核准单价或免租期，自动重算报价并更新方案书
        adj_rent = decision.get("adjusted_rent_per_sqm")
        adj_free = decision.get("adjusted_free_months")
        updated_quote = quote
        proposal_md = state["proposal_markdown"]

        if adj_rent is not None or adj_free is not None:
            new_rent = float(adj_rent) if adj_rent is not None else quote["proposed_rent_per_sqm"]
            new_free = int(adj_free) if adj_free is not None else quote["free_months"]
            updated_quote = _call_mcp_with_trace(
                rt,
                thread_id,
                "ComplianceReview",
                "calculate_lease_quote",
                {
                    "unit_id": state["selected_unit"]["unit_id"],
                    "proposed_rent_per_sqm": new_rent,
                    "free_months": new_free,
                    "lease_months": 36,
                    "estimated_annual_subsidy_wan": state["subsidy_estimate"].get(
                        "total_estimated_subsidy_wan", 0.0
                    ),
                },
            )
            note = (
                f"审批主管已核准特批方案（核准单价 {new_rent:.2f} 元/㎡·月，免租期 {new_free} 个月）。"
                f"{decision.get('comment') or ''}"
            )
            with rt.tool_ctx.session_factory() as db:
                proposal_md = rt.llm_client.generate_leasing_proposal(
                    lead=state["lead"],
                    selected_unit=state["selected_unit"],
                    policies=state.get("matched_policies") or [],
                    subsidy=state["subsidy_estimate"],
                    quote=updated_quote,
                    compliance_note=note,
                    db=db,
                )

        return {
            "discount_decision": decision,
            "quote": updated_quote,
            "proposal_markdown": proposal_md,
            "current_node": "discount_approval_gate",
        }

    def route_after_discount(
        state: LeasingGraphState,
    ) -> Literal["proposal_confirm_gate", "__end__"]:
        if state.get("final_status") == "rejected":
            return END
        return "proposal_confirm_gate"

    def proposal_confirm_gate_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        gate_payload = {
            "gate": "proposal_confirm",
            "gate_label": "定制招商入驻方案书定稿确认",
            "required_role": "leasing_manager",
            "company_name": state["lead"]["company_name"],
            "unit_code": state["selected_unit"]["unit_code"],
            "proposed_rent_per_sqm": state["quote"]["proposed_rent_per_sqm"],
            "first_year_net_wan": state["quote"]["first_year_net_wan"],
        }
        decision = interrupt(gate_payload)

        rt.event_bus.emit(
            thread_id,
            "hitl_resumed",
            "LeasingAdvisor",
            f"招商专员完成方案书定稿确认：{decision.get('decision')}",
            {"gate": "proposal_confirm", "decision": {"decision": decision.get("decision"), "comment": decision.get("comment", "")}},
        )

        if decision.get("decision") == "reject":
            return {
                "proposal_decision": decision,
                "final_status": "rejected",
                "current_node": "proposal_confirm_gate",
            }

        updated_md = decision.get("proposal_markdown") or state["proposal_markdown"]
        draft_orders = [
            {"category": "法务签约", "department": "法务财务部", "sla_hours": 24, "summary": "合同用印与押金到账核验"},
            {"category": "物业验房", "department": "物业工程部", "sla_hours": 48, "summary": "现场验房交接与装修许可"},
            {"category": "IT网络门禁", "department": "信息化部", "sla_hours": 48, "summary": "光纤开通与梯控门禁授权"},
            {"category": "工商企服", "department": "企业服务部", "sla_hours": 72, "summary": "注册地址证明与首批政策建档"},
        ]
        return {
            "proposal_decision": decision,
            "proposal_markdown": updated_md,
            "onboarding_draft": draft_orders,
            "current_node": "proposal_confirm_gate",
        }

    def route_after_proposal(
        state: LeasingGraphState,
    ) -> Literal["onboarding_confirm_gate", "__end__"]:
        if state.get("final_status") == "rejected":
            return END
        return "onboarding_confirm_gate"

    def onboarding_confirm_gate_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        gate_payload = {
            "gate": "onboarding_confirm",
            "gate_label": "跨部门入驻交付拆单确认",
            "required_role": "service_specialist",
            "company_name": state["lead"]["company_name"],
            "unit_code": state["selected_unit"]["unit_code"],
            "draft_workorders": state.get("onboarding_draft") or [],
        }
        decision = interrupt(gate_payload)

        rt.event_bus.emit(
            thread_id,
            "hitl_resumed",
            "TenantOps",
            f"企服专员完成入驻拆单确认：{decision.get('decision')}",
            {"gate": "onboarding_confirm", "decision": decision},
        )

        if decision.get("decision") == "reject":
            return {
                "onboarding_decision": decision,
                "final_status": "rejected",
                "current_node": "onboarding_confirm_gate",
            }
        return {
            "onboarding_decision": decision,
            "current_node": "onboarding_confirm_gate",
        }

    def route_after_onboarding_gate(
        state: LeasingGraphState,
    ) -> Literal["tenant_ops", "__end__"]:
        if state.get("final_status") == "rejected":
            return END
        return "tenant_ops"

    def tenant_ops_node(state: LeasingGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        lead_data = state["lead"]
        unit = state["selected_unit"]
        quote = state["quote"]

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "TenantOps",
            f"企服运营 Agent 启动：锁定房源 {unit['unit_code']}、建立入驻档案并批量拆建跨部门交付工单",
            {"unit_code": unit["unit_code"]},
        )

        # 1. 标记房源为已租
        _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "update_unit_lock",
            {"unit_id": unit["unit_id"], "action": "lease", "lead_id": lead_data["id"]},
        )

        # 2. 创建或更新在园入驻企业档案，并将线索标记为已签约
        with rt.tool_ctx.session_factory() as db:
            tenant = db.scalar(
                select(Tenant).where(Tenant.company_name == lead_data["company_name"])
            )
            today = date.today()
            if tenant is None:
                tenant = Tenant(
                    company_name=lead_data["company_name"],
                    industry=lead_data["industry"],
                    qualifications=lead_data.get("qualifications") or [],
                    contact_name=lead_data["contact_name"],
                    contact_phone=lead_data["contact_phone"],
                    headcount=lead_data.get("headcount", 30),
                    annual_revenue_wan=0.0,
                    unit_id=unit["unit_id"],
                    lease_start_date=today,
                    lease_end_date=today + timedelta(days=365 * 3),
                    monthly_rent=quote["monthly_rent_yuan"],
                    property_fee_monthly=quote["monthly_property_fee_yuan"],
                    expansion_signal=False,
                    expansion_note="",
                    status="onboarding",
                )
                db.add(tenant)
                db.flush()
            lead_obj = db.get(Lead, lead_data["id"])
            if lead_obj is not None:
                lead_obj.status = "contracted"
            db.commit()
            tenant_id = tenant.id

        # 3. 调用 MCP 工具批量拆建 4 张跨部门入驻工单
        wo_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "create_onboarding_workorders",
            {
                "company_name": lead_data["company_name"],
                "unit_code": unit["unit_code"],
                "lead_id": lead_data["id"],
                "tenant_id": tenant_id,
            },
        )
        created_orders = wo_res.get("workorders", [])

        rt.event_bus.emit(
            thread_id,
            "agent_finish",
            "TenantOps",
            f"企服运营 Agent 完成：已生成 {len(created_orders)} 张跨部门入驻交付工单并建立租户档案",
            {"tenant_id": tenant_id, "workorder_count": len(created_orders)},
        )
        rt.event_bus.emit(
            thread_id,
            "workflow_completed",
            "TenantOps",
            f"「{lead_data['company_name']}」招商转化与入驻拆单全流程已完成",
            {"status": "completed", "tenant_id": tenant_id},
        )

        return {
            "onboarding_workorders": created_orders,
            "created_tenant_id": tenant_id,
            "final_status": "completed",
            "current_node": "tenant_ops",
        }

    builder = StateGraph(LeasingGraphState)
    builder.add_node("leasing_advisor", leasing_advisor_node)
    builder.add_node("compliance_review", compliance_review_node)
    builder.add_node("discount_approval_gate", discount_approval_gate_node)
    builder.add_node("proposal_confirm_gate", proposal_confirm_gate_node)
    builder.add_node("onboarding_confirm_gate", onboarding_confirm_gate_node)
    builder.add_node("tenant_ops", tenant_ops_node)

    builder.add_edge(START, "leasing_advisor")
    builder.add_edge("leasing_advisor", "compliance_review")
    builder.add_conditional_edges(
        "compliance_review",
        route_after_compliance,
        {
            "leasing_advisor": "leasing_advisor",
            "discount_approval_gate": "discount_approval_gate",
            "proposal_confirm_gate": "proposal_confirm_gate",
        },
    )
    builder.add_conditional_edges(
        "discount_approval_gate",
        route_after_discount,
        {"proposal_confirm_gate": "proposal_confirm_gate", END: END},
    )
    builder.add_conditional_edges(
        "proposal_confirm_gate",
        route_after_proposal,
        {"onboarding_confirm_gate": "onboarding_confirm_gate", END: END},
    )
    builder.add_conditional_edges(
        "onboarding_confirm_gate",
        route_after_onboarding_gate,
        {"tenant_ops": "tenant_ops", END: END},
    )
    builder.add_edge("tenant_ops", END)

    return builder.compile(checkpointer=checkpointer)
