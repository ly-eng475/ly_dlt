"""在园企业续约与扩租稳企多 Agent 工作流（复用 TenantOps + ComplianceReview + HITL 卡点 4）。"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.leasing_graph import AgentRuntimeContext, _call_mcp_with_trace
from app.db.models import Tenant, TenantAlert


class RenewalGraphState(TypedDict, total=False):
    thread_id: str
    alert_id: int
    tenant_id: int
    proposed_discount_pct: float
    proposed_free_months: int
    tenant_profile: dict[str, Any]
    matched_policies: list[dict[str, Any]]
    subsidy_estimate: dict[str, Any]
    quote: dict[str, Any]
    compliance_result: dict[str, Any]
    compliance_summary: str
    proposal_markdown: str
    renewal_decision: dict[str, Any]
    renewal_workorder: dict[str, Any]
    final_status: str
    current_node: str


def build_renewal_graph(checkpointer: Any, rt: AgentRuntimeContext) -> Any:
    """构建并编译在园租户续约/扩租审批 LangGraph 状态图（含 HITL 卡点 4）。"""

    def tenant_ops_prepare_node(state: RenewalGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        tenant_id = state["tenant_id"]
        discount_pct = float(state.get("proposed_discount_pct", 5.0))
        free_months = int(state.get("proposed_free_months", 2))

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "TenantOps",
            "企服运营 Agent 启动：调取在园企业档案并结合稳企政策测算续约优惠方案",
            {"tenant_id": tenant_id},
        )

        profile = _call_mcp_with_trace(
            rt, thread_id, "TenantOps", "get_tenant_profile", {"tenant_id": tenant_id}
        )
        if not profile.get("found"):
            raise ValueError(f"在园租户 ID={tenant_id} 不存在")

        pol_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "search_policies",
            {
                "query": f"在园企业 续约 扩租 稳企扶持 {profile['industry']}",
                "industry": profile["industry"],
                "qualifications": list(set((profile.get("qualifications") or []) + ["在园续租企业"])),
                "building_type": profile["building_type"],
                "top_k": 3,
            },
        )
        policies = pol_res.get("policies", [])

        current_unit_rent = round(profile["monthly_rent"] / max(profile["area_sqm"], 1.0), 2)
        target_rent = round(current_unit_rent * (1.0 - discount_pct / 100.0), 2)

        subsidy_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "estimate_policy_subsidy",
            {
                "policy_codes": [p["policy_code"] for p in policies],
                "area_sqm": profile["area_sqm"],
                "rent_per_sqm": target_rent,
                "qualifications": profile.get("qualifications") or [],
                "headcount": profile.get("headcount", 40),
            },
        )

        quote_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "calculate_lease_quote",
            {
                "unit_id": profile["unit_id"],
                "proposed_rent_per_sqm": target_rent,
                "free_months": free_months,
                "lease_months": 24,
                "estimated_annual_subsidy_wan": subsidy_res.get("total_estimated_subsidy_wan", 0.0),
            },
        )

        proposal_md = rt.llm_client.generate_renewal_proposal(
            tenant=profile,
            policies=policies,
            quote=quote_res,
        )

        rt.event_bus.emit(
            thread_id,
            "agent_finish",
            "TenantOps",
            f"企服运营 Agent 完成续约方案测算：建议单价 {quote_res['proposed_rent_per_sqm']:.2f} 元/㎡·月，免租 {free_months} 个月",
            {"proposed_rent_per_sqm": quote_res["proposed_rent_per_sqm"]},
        )

        return {
            "tenant_profile": profile,
            "matched_policies": policies,
            "subsidy_estimate": subsidy_res,
            "quote": quote_res,
            "proposal_markdown": proposal_md,
            "current_node": "tenant_ops_prepare",
        }

    def compliance_review_node(state: RenewalGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        profile = state["tenant_profile"]
        quote = state["quote"]
        policies = state.get("matched_policies") or []

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "ComplianceReview",
            "合规风控 Agent 启动：核验续约优惠单价、免租期与政策匹配合规性",
            {"unit_id": profile["unit_id"]},
        )
        compliance = _call_mcp_with_trace(
            rt,
            thread_id,
            "ComplianceReview",
            "check_compliance_rules",
            {
                "unit_id": profile["unit_id"],
                "industry": profile["industry"],
                "proposed_rent_per_sqm": quote["proposed_rent_per_sqm"],
                "free_months": quote["free_months"],
                "policy_codes": [p["policy_code"] for p in policies],
            },
        )
        summary = rt.llm_client.generate_compliance_summary(compliance)
        rt.event_bus.emit(
            thread_id,
            "agent_finish",
            "ComplianceReview",
            summary,
            {"passed": compliance["passed"]},
        )
        return {
            "compliance_result": compliance,
            "compliance_summary": summary,
            "current_node": "compliance_review",
        }

    def renewal_approval_gate_node(state: RenewalGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        profile = state["tenant_profile"]
        quote = state["quote"]

        gate_payload = {
            "gate": "renewal_approval",
            "gate_label": "在园企业续租/扩租优惠下发审批",
            "required_role": "approval_director",
            "company_name": profile["company_name"],
            "unit_code": profile["unit_code"],
            "days_until_expiry": profile["days_until_expiry"],
            "proposed_rent_per_sqm": quote["proposed_rent_per_sqm"],
            "floor_rent_per_sqm": quote["floor_rent_per_sqm"],
            "free_months": quote["free_months"],
            "summary": state["compliance_summary"],
        }
        decision = interrupt(gate_payload)

        rt.event_bus.emit(
            thread_id,
            "hitl_resumed",
            "ComplianceReview",
            f"审批主管完成续约优惠裁决：{decision.get('decision')}",
            {"gate": "renewal_approval", "decision": decision},
        )

        if decision.get("decision") == "reject":
            with rt.tool_ctx.session_factory() as db:
                alert = db.get(TenantAlert, state["alert_id"])
                if alert is not None:
                    alert.status = "open"
                    db.commit()
            return {
                "renewal_decision": decision,
                "final_status": "rejected",
                "current_node": "renewal_approval_gate",
            }
        return {
            "renewal_decision": decision,
            "current_node": "renewal_approval_gate",
        }

    def route_after_renewal_gate(
        state: RenewalGraphState,
    ) -> Literal["tenant_ops_execute", "__end__"]:
        if state.get("final_status") == "rejected":
            return END
        return "tenant_ops_execute"

    def tenant_ops_execute_node(state: RenewalGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        profile = state["tenant_profile"]
        quote = state["quote"]

        rt.event_bus.emit(
            thread_id,
            "agent_start",
            "TenantOps",
            f"企服运营 Agent 启动：推送「{profile['company_name']}」续约方案并生成企服跟进工单",
            {"tenant_id": profile["tenant_id"]},
        )

        ticket_res = _call_mcp_with_trace(
            rt,
            thread_id,
            "TenantOps",
            "dispatch_service_ticket",
            {
                "tenant_id": profile["tenant_id"],
                "title": f"{profile['company_name']} 续约稳企优惠方案对接与签约跟进",
                "description": (
                    f"审批主管已核准续约优惠方案（建议单价 {quote['proposed_rent_per_sqm']:.2f} 元/㎡·月，"
                    f"免租期 {quote['free_months']} 个月），请企服专员联合招商专员推进续租签约。"
                ),
            },
        )

        with rt.tool_ctx.session_factory() as db:
            alert = db.get(TenantAlert, state["alert_id"])
            if alert is not None:
                alert.status = "resolved"
            tenant = db.get(Tenant, profile["tenant_id"])
            if tenant is not None:
                tenant.status = "renewing"
            db.commit()

        rt.event_bus.emit(
            thread_id,
            "workflow_completed",
            "TenantOps",
            f"「{profile['company_name']}」续约优惠审批与跟进工单派发已闭环",
            {"status": "completed", "workorder": ticket_res.get("workorder")},
        )

        return {
            "renewal_workorder": ticket_res.get("workorder", {}),
            "final_status": "completed",
            "current_node": "tenant_ops_execute",
        }

    builder = StateGraph(RenewalGraphState)
    builder.add_node("tenant_ops_prepare", tenant_ops_prepare_node)
    builder.add_node("compliance_review", compliance_review_node)
    builder.add_node("renewal_approval_gate", renewal_approval_gate_node)
    builder.add_node("tenant_ops_execute", tenant_ops_execute_node)

    builder.add_edge(START, "tenant_ops_prepare")
    builder.add_edge("tenant_ops_prepare", "compliance_review")
    builder.add_edge("compliance_review", "renewal_approval_gate")
    builder.add_conditional_edges(
        "renewal_approval_gate",
        route_after_renewal_gate,
        {"tenant_ops_execute": "tenant_ops_execute", END: END},
    )
    builder.add_edge("tenant_ops_execute", END)

    return builder.compile(checkpointer=checkpointer)
