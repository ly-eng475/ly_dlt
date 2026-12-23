"""第 3 步三道独立工具安检门（Pydantic 入参校验 → RBAC 权限校验 → L0/L1/L2 风险分级）与第 5 步二次复查。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ROLE_LABELS
from app.db.models import LeasingFollowupTask, ServiceTicket, Tenant, User

RiskLevel = Literal["L0", "L1", "L2"]

# 严格工单状态机：禁止 Agent 越级跳状态
ALLOWED_TICKET_TRANSITIONS: dict[str, set[str]] = {
    "open": {"assigned", "cancelled"},
    "assigned": {"in_progress", "cancelled"},
    "in_progress": {"resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
    "cancelled": set(),
}

# ==================== 15 个 FastMCP 工具 Pydantic 入参校验模型 ====================


class QueryParkKpisInput(BaseModel):
    include_building_breakdown: bool = True


class QueryOccupancyStatisticsInput(BaseModel):
    building_code: str | None = None
    min_vacant_days: int = Field(default=0, ge=0)


class QueryEnterpriseDistributionInput(BaseModel):
    industry: str | None = None


class QueryVacantSpacesInput(BaseModel):
    building_type: str | None = None
    industry: str | None = None
    min_area_sqm: float = Field(default=0.0, ge=0)
    max_area_sqm: float | None = Field(default=None, gt=0)
    min_vacant_days: int = Field(default=0, ge=0)
    max_budget_per_sqm: float | None = Field(default=None, gt=0)


class QueryEnterpriseRequirementsInput(BaseModel):
    company_keyword: str | None = None
    industry: str | None = None
    status: str | None = None


class MatchEnterpriseToSpaceInput(BaseModel):
    company_name: str = Field(min_length=1)
    required_area_sqm: float | None = Field(default=None, gt=0)
    budget_per_sqm: float | None = Field(default=None, gt=0)
    industry: str | None = None
    min_vacant_days: int = Field(default=0, ge=0)


class CalculateLeasePlanInput(BaseModel):
    unit_code: str = Field(min_length=2)
    proposed_rent_per_sqm: float | None = Field(default=None, gt=0)
    lease_months: int = Field(default=36, ge=12, le=120)
    free_months: int = Field(default=1, ge=0, le=6)
    apply_subsidy_estimate: bool = True
    qualifications: list[str] = Field(default_factory=list)


class CreateLeasingFollowupTaskInput(BaseModel):
    company_name: str = Field(min_length=1)
    unit_code: str = Field(min_length=2)
    followup_time: str = Field(min_length=4)
    assignee_name: str = Field(default="陈明远", min_length=1)
    proposed_rent_per_sqm: float = Field(gt=0)
    lease_months: int = Field(default=36, ge=12, le=120)
    free_months: int = Field(default=1, ge=0, le=6)
    notes: str = ""
    idempotency_key: str | None = None


class RetrieveIndustryPolicyInput(BaseModel):
    query: str = Field(min_length=2)
    industry: str | None = None
    doc_type: str | None = None
    top_k: int = Field(default=4, ge=1, le=10)


class QueryEnterpriseProfileInput(BaseModel):
    company_name: str | None = None
    unit_code: str | None = None
    enterprise_id: int | None = None


class QueryTicketStatusInput(BaseModel):
    ticket_no: str | None = None
    company_name: str | None = None
    ticket_type: Literal["policy_application", "enterprise_request", "repair_request"] | None = None
    status: str | None = None


class CreateServiceTicketInput(BaseModel):
    ticket_type: Literal["policy_application", "enterprise_request", "repair_request"]
    company_name: str = Field(min_length=1)
    unit_code: str = Field(default="")
    category: str = Field(default="综合服务")
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2)
    priority: Literal["high", "medium", "low"] = "medium"
    idempotency_key: str | None = None


class AssignTicketInput(BaseModel):
    ticket_no: str = Field(min_length=4)
    assignee_name: str = Field(min_length=1)
    assignee_group: str = Field(default="暖通空调组")
    dispatch_note: str = ""
    idempotency_key: str | None = None


class UpdateTicketStatusInput(BaseModel):
    ticket_no: str = Field(min_length=4)
    new_status: Literal["in_progress", "resolved", "cancelled"]
    resolution_summary: str = ""


class CloseTicketInput(BaseModel):
    ticket_no: str = Field(min_length=4)
    closing_note: str = Field(default="已回访确认处置完成，准予结案。")
    idempotency_key: str | None = None


# ==================== 工具元策略表（Agent 归属、Pydantic 模型、允许角色、L0/L1/L2 与 HITL 标记） ====================


@dataclass(frozen=True)
class ToolPolicySpec:
    name: str
    agent: str
    domain: str
    risk_level: RiskLevel
    requires_hitl: bool
    required_approver_roles: tuple[str, ...]
    allowed_caller_roles: tuple[str, ...]
    input_model: type[BaseModel]
    description: str


TOOL_POLICIES: dict[str, ToolPolicySpec] = {
    # Agent 1: ParkInsightAgent（3 个 L0）
    "query_park_kpis": ToolPolicySpec(
        name="query_park_kpis",
        agent="ParkInsightAgent",
        domain="经营分析（L0 只读）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher"),
        input_model=QueryParkKpisInput,
        description="查询园区整体出租率、空置率、在园企业数、月度租金营收与待办概览。",
    ),
    "query_occupancy_statistics": ToolPolicySpec(
        name="query_occupancy_statistics",
        agent="ParkInsightAgent",
        domain="经营分析（L0 只读）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher"),
        input_model=QueryOccupancyStatisticsInput,
        description="按楼宇统计出租率、空置面积及空置超过指定天数的空间清单。",
    ),
    "query_enterprise_distribution": ToolPolicySpec(
        name="query_enterprise_distribution",
        agent="ParkInsightAgent",
        domain="经营分析（L0 只读）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher"),
        input_model=QueryEnterpriseDistributionInput,
        description="统计在园企业行业分布、高新/专精特新资质占比及营收纳税结构。",
    ),
    # Agent 2: AssetDecisionAgent（4 个 L0 + 1 个 L1）
    "query_vacant_spaces": ToolPolicySpec(
        name="query_vacant_spaces",
        agent="AssetDecisionAgent",
        domain="招商决策（L0 / L1）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher"),
        input_model=QueryVacantSpacesInput,
        description="按楼宇类型、行业准入、面积、空置时长与预算筛选空置空间单元。",
    ),
    "query_enterprise_requirements": ToolPolicySpec(
        name="query_enterprise_requirements",
        agent="AssetDecisionAgent",
        domain="招商决策（L0 / L1）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager"),
        input_model=QueryEnterpriseRequirementsInput,
        description="查询潜在入驻或扩租企业的招商需求线索与空间约束条件。",
    ),
    "match_enterprise_to_space": ToolPolicySpec(
        name="match_enterprise_to_space",
        agent="AssetDecisionAgent",
        domain="招商决策（L0 / L1）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager"),
        input_model=MatchEnterpriseToSpaceInput,
        description="结合企业面积、预算、层高承重与业态准入对空置房源进行智能配对与综合评分。",
    ),
    "calculate_lease_plan": ToolPolicySpec(
        name="calculate_lease_plan",
        agent="AssetDecisionAgent",
        domain="招商决策（L0 / L1）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager"),
        input_model=CalculateLeasePlanInput,
        description="确定性测算多年度租赁方案草稿（月租、物业费、免租期、押金与扣补贴净成本，非正式报价承诺）。",
    ),
    "create_leasing_followup_task": ToolPolicySpec(
        name="create_leasing_followup_task",
        agent="AssetDecisionAgent",
        domain="招商决策（L0 / L1）",
        risk_level="L1",
        requires_hitl=True,
        required_approver_roles=("leasing_manager", "park_admin"),
        allowed_caller_roles=("park_admin", "leasing_manager"),
        input_model=CreateLeasingFollowupTaskInput,
        description="【L1 本人确认写入】在 CRM 中创建正式招商带看或回访跟进任务。",
    ),
    # Agent 3: EnterpriseServiceAgent（3 个 L0 + 4 个写工具）
    "retrieve_industry_policy": ToolPolicySpec(
        name="retrieve_industry_policy",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"),
        input_model=RetrieveIndustryPolicyInput,
        description="调用 Policy RAG 混合检索引擎（过滤过期/权限 + Milvus 双路 WeightedRanker + Rerank + 父块恢复 + 证据质检）。",
    ),
    "query_enterprise_profile": ToolPolicySpec(
        name="query_enterprise_profile",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"),
        input_model=QueryEnterpriseProfileInput,
        description="查询在园企业档案、承租单元、物业维保服务边界及近期工单（租户角色仅限本企业）。",
    ),
    "query_ticket_status": ToolPolicySpec(
        name="query_ticket_status",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L0",
        requires_hitl=False,
        required_approver_roles=(),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"),
        input_model=QueryTicketStatusInput,
        description="查询统一企业服务工单中心的工单进度、派单人与当前状态（租户仅限本企业）。",
    ),
    "create_service_ticket": ToolPolicySpec(
        name="create_service_ticket",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L1",
        requires_hitl=True,
        required_approver_roles=("tenant_user", "ops_dispatcher", "park_admin", "leasing_manager"),
        allowed_caller_roles=("park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"),
        input_model=CreateServiceTicketInput,
        description="【L1 本人确认写入】校验企业身份与物业范围后提交统一服务工单（政策申请/企服诉求/故障报修）。",
    ),
    "assign_ticket": ToolPolicySpec(
        name="assign_ticket",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L2",
        requires_hitl=True,
        required_approver_roles=("ops_dispatcher", "park_admin"),
        allowed_caller_roles=("park_admin", "ops_dispatcher"),
        input_model=AssignTicketInput,
        description="【L2 管理员审批写入】将 open 状态工单正式派发给指定物业/企服处理班组（如张师傅）。",
    ),
    "update_ticket_status": ToolPolicySpec(
        name="update_ticket_status",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L2",
        requires_hitl=False,
        required_approver_roles=("ops_dispatcher", "park_admin"),
        allowed_caller_roles=("park_admin", "ops_dispatcher"),
        input_model=UpdateTicketStatusInput,
        description="【L2 受控状态机】按合法状态机推进已派工单进度（assigned → in_progress → resolved）。",
    ),
    "close_ticket": ToolPolicySpec(
        name="close_ticket",
        agent="EnterpriseServiceAgent",
        domain="企业综合服务（RAG + 统一工单）",
        risk_level="L2",
        requires_hitl=True,
        required_approver_roles=("ops_dispatcher", "park_admin"),
        allowed_caller_roles=("park_admin", "ops_dispatcher"),
        input_model=CloseTicketInput,
        description="【L2 管理员审批写入】核验 resolved 状态后正式关闭工单并归档审计。",
    ),
}


@dataclass
class SecurityGateResult:
    """三道工具安检门的综合核验结果。"""

    passed: bool
    gate_failed: str | None = None
    reason: str = ""
    spec: ToolPolicySpec | None = None
    validated_args: dict[str, Any] | None = None


def run_three_security_gates(
    *,
    tool_name: str,
    raw_arguments: dict[str, Any],
    user_role: str,
    user_tenant_id: int | None,
    db: Session,
) -> SecurityGateResult:
    """严格按序执行三道独立安检门：① Pydantic 入参校验 → ② RBAC 与租户隔离校验 → ③ Tool Policy 风险分级。"""
    spec = TOOL_POLICIES.get(tool_name)
    if spec is None:
        return SecurityGateResult(passed=False, gate_failed="policy", reason=f"未注册的 MCP 工具：{tool_name}")

    # 第 1 关：Pydantic 参数校验
    try:
        validated = spec.input_model.model_validate(raw_arguments).model_dump()
    except ValidationError as exc:
        msg = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in exc.errors())
        return SecurityGateResult(
            passed=False,
            gate_failed="pydantic_validation",
            reason=f"Pydantic 入参校验未通过：{msg}",
            spec=spec,
        )

    # 第 2 关：身份与业务权限校验（服务端硬鉴权 + 租户跨企防越权）
    if user_role not in spec.allowed_caller_roles:
        allowed_cn = " / ".join(ROLE_LABELS.get(r, r) for r in spec.allowed_caller_roles)
        return SecurityGateResult(
            passed=False,
            gate_failed="rbac_permission",
            reason=f"权限校验拦截：角色【{ROLE_LABELS.get(user_role, user_role)}】无权调用 {tool_name}（允许角色：{allowed_cn}）",
            spec=spec,
            validated_args=validated,
        )

    if user_role == "tenant_user":
        own_tenant = db.get(Tenant, user_tenant_id) if user_tenant_id else None
        if own_tenant is None:
            return SecurityGateResult(
                passed=False,
                gate_failed="rbac_permission",
                reason="受限租户账号未绑定有效入驻企业档案",
                spec=spec,
                validated_args=validated,
            )
        own_unit_code = own_tenant.unit.unit_code if own_tenant.unit else ""
        # 防止受限租户通过改参数查询或提单别家公司/别家房源
        target_company = str(validated.get("company_name") or "").strip()
        target_unit = str(validated.get("unit_code") or "").strip().upper()
        target_eid = validated.get("enterprise_id")
        if target_eid is not None and int(target_eid) != own_tenant.id:
            return SecurityGateResult(
                passed=False,
                gate_failed="rbac_permission",
                reason="租户数据隔离拦截：无权查看或操作其他企业档案",
                spec=spec,
                validated_args=validated,
            )
        if target_company and target_company not in own_tenant.company_name and own_tenant.company_name not in target_company:
            return SecurityGateResult(
                passed=False,
                gate_failed="rbac_permission",
                reason=f"租户数据隔离拦截：仅允许操作本企业（{own_tenant.company_name}），禁止跨企业访问「{target_company}」",
                spec=spec,
                validated_args=validated,
            )
        if target_unit and own_unit_code and target_unit != own_unit_code.upper():
            return SecurityGateResult(
                passed=False,
                gate_failed="rbac_permission",
                reason=f"租户数据隔离拦截：仅允许报修或查询本企业承租单元（{own_unit_code}），禁止越权操作 {target_unit}",
                spec=spec,
                validated_args=validated,
            )

    # 第 3 关：Tool Policy 风险分级完成
    return SecurityGateResult(
        passed=True,
        spec=spec,
        validated_args=validated,
        reason=f"三道安检通过（风险分级：{spec.risk_level}）",
    )


def recheck_before_write(
    *,
    tool_name: str,
    validated_args: dict[str, Any],
    approver: User,
    initiator_username: str,
    idempotency_key: str,
    db: Session,
) -> tuple[bool, str]:
    """第 5.2 步恢复后二次复查：核验审批人真权限 + 工单严格状态机 + 幂等键防重单。"""
    spec = TOOL_POLICIES.get(tool_name)
    if spec is None:
        return False, f"未知写工具：{tool_name}"

    # 1. 二次核验审批人真权限
    if spec.risk_level == "L1":
        if approver.username != initiator_username and approver.role != "park_admin":
            return False, f"L1 本人确认校验失败：需由发起人（{initiator_username}）或园区总经理确认"
    elif spec.risk_level == "L2":
        if approver.role not in spec.required_approver_roles:
            allowed_cn = " / ".join(ROLE_LABELS.get(r, r) for r in spec.required_approver_roles)
            return False, f"L2 审批权限复查失败：当前角色无权批准 {tool_name}，需要：{allowed_cn}"

    # 2. 二次核验幂等键（防前端连点重单）
    if idempotency_key:
        if tool_name == "create_leasing_followup_task":
            dup = db.scalar(
                select(LeasingFollowupTask).where(
                    LeasingFollowupTask.idempotency_key == idempotency_key
                )
            )
            if dup is not None:
                return False, f"幂等键拦截：跟进任务 {dup.task_no} 已创建，已阻止重复写入"
        elif tool_name == "create_service_ticket":
            dup_tk = db.scalar(
                select(ServiceTicket).where(ServiceTicket.idempotency_key == idempotency_key)
            )
            if dup_tk is not None:
                return False, f"幂等键拦截：服务工单 {dup_tk.ticket_no} 已提交，已阻止重复建单"

    # 3. 二次核验既有工单状态机
    if tool_name == "assign_ticket":
        ticket = db.scalar(
            select(ServiceTicket).where(ServiceTicket.ticket_no == validated_args["ticket_no"])
        )
        if ticket is None:
            return False, f"工单 {validated_args['ticket_no']} 不存在"
        if "assigned" not in ALLOWED_TICKET_TRANSITIONS.get(ticket.status, set()):
            return False, f"工单状态机拦截：当前状态为 {ticket.status}，仅 open 状态工单允许派单"
    elif tool_name == "close_ticket":
        ticket = db.scalar(
            select(ServiceTicket).where(ServiceTicket.ticket_no == validated_args["ticket_no"])
        )
        if ticket is None:
            return False, f"工单 {validated_args['ticket_no']} 不存在"
        if "closed" not in ALLOWED_TICKET_TRANSITIONS.get(ticket.status, set()):
            return False, f"工单状态机拦截：当前状态为 {ticket.status}，必须先流转至 resolved 后才允许关单"

    return True, "二次复查通过（权限、业务状态机与幂等键核验均有效）"
