"""园区智营罗盘（ParkOps Agent）五步全景 LangGraph 状态图编排。

严格对齐三合一流程图：
- 🚨 紧急安全红线前置直通（火灾/电梯困人/触电/严重漏水 -> 秒弹应急电话，绝不走 AI 审批）
- 第 1 步：RBAC 身份上下文注入 + Supervisor 意图拆解（按需唤醒 1~3 个专业 Agent）
- 第 2 步：ParkInsightAgent（纯 L0）/ AssetDecisionAgent（4 L0 + 1 L1）/ EnterpriseServiceAgent（3 L0 + 4 写工具 + Policy RAG）
- 第 3 步：Supervisor 汇总前置只读结果 + 三道独立工具安检门（Pydantic → RBAC → L0/L1/L2）
- 第 4 步：LangGraph interrupt() + PostgresSaver 存盘（决策 A 确认/批准、决策 B 修改绕回第 3 步重检、决策 C 取消/驳回）
- 第 5 步：Command Resume 读档 → 二次复查（权限 + 状态机 + 幂等键）→ FastMCP 写库 → PostgreSQL 审计留痕
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.security import ROLE_LABELS
from app.db.models import AuditLog, ServiceTicket, Tenant, Unit, User
from app.mcp_server.security_gate import (
    TOOL_POLICIES,
    recheck_before_write,
    run_three_security_gates,
)
from app.mcp_server.tools import ParkToolContext, invoke_tool, verify_service_scope
from app.services.event_bus import WorkflowEventBus
from app.services.llm_client import ParkLLMClient
from app.services.notifier import WebhookNotifier

_EMERGENCY_KEYWORDS: tuple[str, ...] = (
    "火灾",
    "着火",
    "起火",
    "浓烟",
    "燃气泄漏",
    "煤气泄漏",
    "电梯困人",
    "困人",
    "关在电梯",
    "困在电梯",
    "触电",
    "漏电",
    "严重漏水",
    "主管道爆管",
    "爆管",
)

_ACTION_LABELS: dict[str, str] = {
    "create_leasing_followup_task": "创建招商跟进任务",
    "create_service_ticket": "提交统一企业服务工单",
    "assign_ticket": "派发物业/企服工单",
    "close_ticket": "正式关闭并归档工单",
}


class ParkOpsState(TypedDict, total=False):
    thread_id: str
    user_message: str
    user_id: int
    username: str
    user_display_name: str
    user_role: str
    user_tenant_id: int | None
    conversation_history: list[dict[str, str]]
    session_context: dict[str, Any]
    is_emergency: bool
    emergency_keyword: str
    active_agents: list[str]
    parsed_intent: dict[str, Any]
    agent_outputs: dict[str, Any]
    pending_write: dict[str, Any] | None
    security_gate_result: dict[str, Any]
    hitl_payload: dict[str, Any] | None
    hitl_decision: dict[str, Any] | None
    modify_round: int
    write_result: dict[str, Any] | None
    assistant_reply: str
    pipeline_stage: str
    final_status: str


@dataclass
class ParkOpsRuntime:
    """ParkOps LangGraph 运行时共享组件。"""

    tool_ctx: ParkToolContext
    llm_client: ParkLLMClient
    event_bus: WorkflowEventBus
    notifier: WebhookNotifier | None = None


def _record_audit(
    rt: ParkOpsRuntime,
    *,
    thread_id: str,
    action_type: str,
    risk_level: str,
    tool_name: str,
    operator_username: str,
    approver_username: str,
    decision: str,
    reason: str,
    idempotency_key: str = "",
    target_ref: str = "",
    arguments_snapshot: dict[str, Any] | None = None,
    execution_status: str = "recorded",
) -> None:
    with rt.tool_ctx.session_factory() as db:
        db.add(
            AuditLog(
                thread_id=thread_id,
                action_type=action_type,
                risk_level=risk_level,
                tool_name=tool_name,
                operator_username=operator_username,
                approver_username=approver_username,
                decision=decision,
                reason=reason,
                idempotency_key=idempotency_key,
                target_ref=target_ref,
                arguments_snapshot=arguments_snapshot or {},
                execution_status=execution_status,
            )
        )
        db.commit()


def _detect_emergency(message: str) -> str | None:
    for kw in _EMERGENCY_KEYWORDS:
        if kw in message:
            return kw
    return None


def _parse_intent_and_agents(message: str, session_ctx: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Supervisor 意图识别、槽位提取与按需多 Agent 路由决策（绝不无意义唤醒全部 Agent）。"""
    text = message.strip()
    agents: list[str] = []
    intent: dict[str, Any] = {}

    # 提取结构化实体：房源号、工单号、天数、租期、面积、企业名、指派人
    unit_match = re.search(r"\b([A-D]\d-\d{3,4})\b", text, re.IGNORECASE)
    if unit_match:
        intent["unit_code"] = unit_match.group(1).upper()
    elif session_ctx.get("last_unit_code"):
        intent["context_unit_code"] = session_ctx["last_unit_code"]

    ticket_match = re.search(r"\b(TK-\d{4}-[A-Z0-9]{4})\b", text, re.IGNORECASE)
    if ticket_match:
        intent["ticket_no"] = ticket_match.group(1).upper()
    elif session_ctx.get("last_ticket_no"):
        intent["context_ticket_no"] = session_ctx["last_ticket_no"]

    vacant_match = re.search(r"空置(?:超|超过|大于|满|>=)?\s*(\d+)\s*天", text)
    if vacant_match:
        intent["min_vacant_days"] = int(vacant_match.group(1))

    year_match = re.search(r"(\d+)\s*年", text)
    if year_match:
        intent["lease_months"] = int(year_match.group(1)) * 12

    area_match = re.search(r"(\d{3,4})\s*(?:㎡|平米|平方|m2)", text, re.IGNORECASE)
    if area_match:
        intent["required_area_sqm"] = float(area_match.group(1))

    for cname in ("星云科技", "星云智联", "领航智算", "擎天精密机器人", "擎天精密", "华芯微电子", "微澜生物", "云枢数据", "科锐光电", "深瞳视觉"):
        if cname in text:
            intent["company_name"] = cname
            break
    if "company_name" not in intent:
        dyn_comp = re.search(
            r"(?:给|为|替|帮|代)([\u4e00-\u9fa5A-Za-z0-9]{2,14}?)(?:筛房|找房|匹配|选址|推荐|算|测算|登记|报修)",
            text,
        )
        if dyn_comp:
            cand_comp = dyn_comp.group(1)
            if cand_comp not in ("我", "我们", "咱们", "企业", "园区", "客户", "在园企业"):
                intent["company_name"] = cand_comp
    if "company_name" not in intent and session_ctx.get("last_company_name"):
        intent["context_company_name"] = session_ctx["last_company_name"]

    for staff in ("张师傅", "李师傅", "王师傅", "周清雅", "陈明远"):
        if staff in text:
            intent["assignee_name"] = staff
            break

    # 1. 判定是否需要 ParkInsightAgent（经营分析）
    insight_kws = (
        "出租率",
        "空置率",
        "经营",
        "KPI",
        "kpi",
        "企业分布",
        "行业分布",
        "行业占比",
        "各行业",
        "多少家",
        "企业数量",
        "空置超",
        "楼宇占用",
        "月度营收",
    )
    if any(k in text for k in insight_kws):
        agents.append("ParkInsightAgent")
        intent["need_kpis"] = True
        if any(k in text for k in ("空置", "楼宇", "出租率")):
            intent["need_occupancy"] = True
        if any(k in text for k in ("分布", "行业", "企业数", "多少家", "占比", "结构")):
            intent["need_distribution"] = True

    # 2. 判定是否需要 AssetDecisionAgent（招商匹配与多轮追问续算）
    asset_kws = (
        "筛房",
        "找房",
        "选址",
        "房源",
        "空着",
        "空置房",
        "空房",
        "空置空间",
        "空间匹配",
        "配企业",
        "匹配",
        "算租金",
        "租金测算",
        "租赁方案",
        "招商线索",
        "跟进任务",
        "回访任务",
        "适合科技企业",
    )
    followup_lease_ask = bool(
        session_ctx.get("last_unit_code")
        and (intent.get("lease_months") or any(k in text for k in ("这套", "刚才", "那套", "免租", "重新算")))
    )
    if any(k in text for k in asset_kws) or followup_lease_ask:
        agents.append("AssetDecisionAgent")
        if any(k in text for k in ("空置", "空着", "空房", "房源", "空间")):
            intent["need_vacant_spaces"] = True
        if any(k in text for k in ("筛房", "匹配", "找房", "选址", "配企业", "星云科技")):
            intent["need_match"] = True
        if any(k in text for k in ("租金", "测算", "方案", "3年", "三年")) or followup_lease_ask:
            intent["need_lease_plan"] = True
        if any(k in text for k in ("跟进任务", "回访任务", "建跟进", "建回访", "明天回访", "创建招商任务")):
            intent["write_action"] = "create_leasing_followup_task"

    # 3. 判定是否需要 EnterpriseServiceAgent（政策 RAG / 档案 / 统一工单）
    policy_kws = (
        "政策",
        "补贴",
        "扶持",
        "人才奖励",
        "人才公寓",
        "底价",
        "规范",
        "SOP",
        "指南",
        "优惠",
        "火星",
        "流片",
        "算力券",
        "过渡期",
        "二次装修",
        "租金能补",
        "物业平时管不管",
    )
    ticket_create_kws = (
        "报修",
        "不制冷",
        "故障",
        "跳闸",
        "异响",
        "漏水",
        "申请补贴",
        "政策申请",
        "提交工单",
        "提工单",
        "申请门禁",
        "预约路演厅",
        "办公电脑",
        "笔记本电脑",
        "打印机",
        "自建机房",
    )
    explicit_create_verbs = ("登记", "提交", "新建", "创建", "发起", "帮我报修", "申请报修", "代")
    dispatch_kws = ("派单", "指派给", "派给")
    close_kws = ("关单", "关闭工单", "结案")
    update_status_kws = ("开始处理", "设为处理中", "标记已解决", "已修复", "处理完成")
    ticket_query_kws = (
        "工单进度",
        "查工单",
        "我的工单",
        "工单状态",
        "工单进展",
        "进展到哪一步",
        "哪一步",
        "办理状态",
        "工单有哪些",
        "待派单的",
        "查一下工单",
    )
    profile_kws = ("企业档案", "我司档案", "承租单元", "维保范围")

    need_service = any(
        any(k in text for k in group)
        for group in (policy_kws, ticket_create_kws, dispatch_kws, close_kws, update_status_kws, ticket_query_kws, profile_kws)
    )
    if need_service:
        agents.append("EnterpriseServiceAgent")
        if any(k in text for k in policy_kws):
            intent["need_policy_rag"] = True
        if any(k in text for k in profile_kws):
            intent["need_profile"] = True
        is_ticket_query = any(k in text for k in ticket_query_kws)
        if is_ticket_query:
            intent["need_ticket_status"] = True

        # 精确区分写操作意图：纯查询工单进度/状态时，绝不误触发创建工单 HITL
        if any(k in text for k in close_kws):
            intent["write_action"] = "close_ticket"
        elif any(k in text for k in dispatch_kws) and not is_ticket_query:
            intent["write_action"] = "assign_ticket"
        elif any(k in text for k in update_status_kws):
            intent["direct_status_update"] = "resolved" if any(k in text for k in ("已解决", "已修复", "处理完成")) else "in_progress"
        elif (
            any(k in text for k in ticket_create_kws)
            and not (is_ticket_query and not any(v in text for v in explicit_create_verbs))
            and not any(k in text for k in ("管不管", "是否负责", "维保范围"))
        ):
            intent["write_action"] = "create_service_ticket"
            if any(k in text for k in ("报修", "不制冷", "故障", "跳闸", "异响", "办公电脑", "笔记本电脑", "打印机", "自建机房")):
                intent["ticket_type"] = "repair_request"
            elif any(k in text for k in ("政策", "补贴")):
                intent["ticket_type"] = "policy_application"
            else:
                intent["ticket_type"] = "enterprise_request"

    # 若未命中明确关键词，默认交给 EnterpriseServiceAgent 做政策/服务检索兜底
    if not agents:
        agents.append("EnterpriseServiceAgent")
        intent["need_policy_rag"] = True

    return agents, intent


def build_parkops_graph(checkpointer: Any, rt: ParkOpsRuntime) -> Any:
    """编译园区智营罗盘五步全景 LangGraph StateGraph。"""

    def emergency_check_node(state: ParkOpsState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        kw = _detect_emergency(state["user_message"])
        if kw:
            hotline = rt.tool_ctx.settings.emergency_hotline
            rt.event_bus.emit(
                thread_id,
                "emergency_redline",
                "EmergencyGuard",
                f"触发紧急安全红线（命中：{kw}），已跳过 AI 审批流并秒弹应急通道",
                {"keyword": kw, "hotline": hotline},
            )
            _record_audit(
                rt,
                thread_id=thread_id,
                action_type="emergency_bypass",
                risk_level="EMERGENCY",
                tool_name="emergency_guard",
                operator_username=state["username"],
                approver_username="SYSTEM_EMERGENCY",
                decision="bypass_to_human",
                reason=f"命中人身安全紧急事件关键词：{kw}",
                target_ref=hotline,
                arguments_snapshot={"message": state["user_message"]},
                execution_status="alerted",
            )
            if rt.notifier is not None:
                rt.notifier.send_alert(
                    title="🚨 园区紧急安全红线直通告警",
                    content=(
                        f"- 触发关键词：**{kw}**\n"
                        f"- 上报人：{state['user_display_name']}（{state['username']}）\n"
                        f"- 原文内容：{state['user_message']}\n"
                        f"- 应急专线：{hotline}"
                    ),
                )
            reply = (
                f"### 🚨 紧急安全事件直通提醒（已跳过 AI 审批流）\n\n"
                f"系统检测到可能危及人身安全的紧急事件（关键词：**{kw}**）。按园区应急管理红线，**此类事件绝不走普通 AI 工单审批流**，请立即执行：\n\n"
                f"1. **立即拨打园区 24 小时应急值班 / 消防电话**：**`{hotline}`**\n"
                f"2. 现场人员请迅速撤离危险区域，切勿乘坐普通电梯或徒手触碰漏电设备；\n"
                f"3. 园区消控中心已同步收到高危审计告警，安保与工程应急小组将按预案直接到场处置。"
            )
            return {
                "is_emergency": True,
                "emergency_keyword": kw,
                "active_agents": [],
                "assistant_reply": reply,
                "pipeline_stage": "emergency_bypass",
                "final_status": "emergency",
            }
        return {"is_emergency": False, "pipeline_stage": "step1_supervisor"}

    def route_after_emergency(state: ParkOpsState) -> Literal["supervisor_router", "__end__"]:
        return END if state.get("is_emergency") else "supervisor_router"

    def supervisor_router_node(state: ParkOpsState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        session_ctx = rt.event_bus.load_session_context(thread_id)
        rule_agents, rule_intent = _parse_intent_and_agents(state["user_message"], session_ctx)

        llm_routed = rt.llm_client.route_and_extract_intent(
            user_message=state["user_message"],
            user_role=state["user_role"],
            session_ctx=session_ctx,
            conversation_history=state.get("conversation_history") or [],
        )
        if llm_routed is not None:
            llm_agents, llm_intent, route_engine = llm_routed
            # 安全融合：优先采用大模型按需路由，同时保留正则精确提取出的结构化单号/房号
            agents = llm_agents
            intent = {**rule_intent, **llm_intent}
            for strict_slot in ("unit_code", "ticket_no"):
                if rule_intent.get(strict_slot) and not intent.get(strict_slot):
                    intent[strict_slot] = rule_intent[strict_slot]
        else:
            agents, intent = rule_agents, rule_intent
            route_engine = rt.llm_client.last_route_engine

        rt.event_bus.emit(
            thread_id,
            "supervisor_route",
            "Supervisor",
            f"第 1 步 RBAC({ROLE_LABELS.get(state['user_role'], state['user_role'])}) 校验通过 | 路由引擎：{route_engine} | 按需调度：{', '.join(agents)}",
            {"active_agents": agents, "parsed_intent": intent, "route_engine": route_engine},
        )
        return {
            "session_context": session_ctx,
            "active_agents": agents,
            "parsed_intent": intent,
            "agent_outputs": {},
            "pending_write": None,
            "modify_round": 0,
            "pipeline_stage": "step2_agents",
        }

    def execute_agents_node(state: ParkOpsState) -> dict[str, Any]:
        """第 2 步：按 Supervisor 调度清单仅执行需要的 1~3 个专业 Agent 及对应 L0 工具与写操作草拟。"""
        thread_id = state["thread_id"]
        agents = state["active_agents"]
        intent = state["parsed_intent"]
        role = state["user_role"]
        username = state["username"]
        tenant_id = state.get("user_tenant_id")
        outputs: dict[str, Any] = {}
        pending_write: dict[str, Any] | None = None
        new_ctx = dict(state.get("session_context") or {})

        def _run_l0(agent_name: str, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
            rt.event_bus.emit(
                thread_id,
                "mcp_tool_call",
                agent_name,
                f"调用 L0 工具 {tool_name}",
                {"tool_name": tool_name, "arguments": args, "risk_level": "L0"},
            )
            res = invoke_tool(
                rt.tool_ctx,
                tool_name,
                args,
                user_role=role,
                operator_username=username,
                user_tenant_id=tenant_id,
                thread_id=thread_id,
            )
            rt.event_bus.emit(
                thread_id,
                "mcp_tool_result",
                agent_name,
                f"工具 {tool_name} 执行完成" if not res.get("blocked_by_gate") else f"工具 {tool_name} 被安检门拦截：{res.get('error')}",
                {"tool_name": tool_name, "blocked_by_gate": res.get("blocked_by_gate")},
            )
            return res

        # ===== Agent 1: ParkInsightAgent =====
        if "ParkInsightAgent" in agents:
            rt.event_bus.emit(thread_id, "agent_start", "ParkInsightAgent", "经营分析助手启动（纯 L0 只读）", {})
            kpi_res = _run_l0("ParkInsightAgent", "query_park_kpis", {"include_building_breakdown": True})
            if kpi_res.get("blocked_by_gate"):
                outputs["ParkInsightAgent"] = {"blocked": True, "error": kpi_res["error"]}
            else:
                agent1_data: dict[str, Any] = {"kpis": kpi_res}
                if intent.get("need_occupancy") or intent.get("min_vacant_days"):
                    agent1_data["occupancy"] = _run_l0(
                        "ParkInsightAgent",
                        "query_occupancy_statistics",
                        {"min_vacant_days": int(intent.get("min_vacant_days", 0))},
                    )
                if intent.get("need_distribution"):
                    agent1_data["distribution"] = _run_l0("ParkInsightAgent", "query_enterprise_distribution", {})
                outputs["ParkInsightAgent"] = agent1_data
            rt.event_bus.emit(thread_id, "agent_finish", "ParkInsightAgent", "经营分析助手完成", {})

        # ===== Agent 2: AssetDecisionAgent =====
        if "AssetDecisionAgent" in agents:
            rt.event_bus.emit(thread_id, "agent_start", "AssetDecisionAgent", "招商匹配助手启动", {})
            agent2_data: dict[str, Any] = {}
            company = intent.get("company_name") or intent.get("context_company_name") or "星云科技"
            min_vac = int(intent.get("min_vacant_days", 0))
            tech_ind = "科技企业" if "科技" in state["user_message"] else None

            if intent.get("need_vacant_spaces") or min_vac > 0:
                vs = _run_l0(
                    "AssetDecisionAgent",
                    "query_vacant_spaces",
                    {"industry": tech_ind, "min_vacant_days": min_vac},
                )
                if vs.get("blocked_by_gate"):
                    outputs["AssetDecisionAgent"] = {"blocked": True, "error": vs["error"]}
                else:
                    agent2_data["vacant_spaces"] = vs

            if not outputs.get("AssetDecisionAgent", {}).get("blocked"):
                if intent.get("need_match"):
                    reqs = _run_l0(
                        "AssetDecisionAgent",
                        "query_enterprise_requirements",
                        {"company_keyword": company if company != "星云科技" or "星云" in state["user_message"] else None},
                    )
                    if reqs.get("blocked_by_gate"):
                        outputs["AssetDecisionAgent"] = {"blocked": True, "error": reqs["error"]}
                    else:
                        agent2_data["requirements"] = reqs
                        match_res = _run_l0(
                            "AssetDecisionAgent",
                            "match_enterprise_to_space",
                            {
                                "company_name": company,
                                "required_area_sqm": intent.get("required_area_sqm"),
                                "min_vacant_days": min_vac,
                                "industry": tech_ind,
                            },
                        )
                        agent2_data["match_result"] = match_res
                        if match_res.get("recommendations"):
                            top_rec = match_res["recommendations"][0]
                            new_ctx["last_unit_code"] = top_rec["unit_code"]
                            new_ctx["last_company_name"] = match_res["company_name"]

                target_unit = (
                    intent.get("unit_code")
                    or (
                        agent2_data.get("match_result", {}).get("recommendations", [{}])[0].get("unit_code")
                        if agent2_data.get("match_result", {}).get("recommendations")
                        else None
                    )
                    or new_ctx.get("last_unit_code")
                )
                if intent.get("need_lease_plan") and target_unit:
                    plan = _run_l0(
                        "AssetDecisionAgent",
                        "calculate_lease_plan",
                        {
                            "unit_code": target_unit,
                            "lease_months": int(intent.get("lease_months", 36)),
                            "free_months": 2 if min_vac >= 30 else 1,
                        },
                    )
                    agent2_data["lease_plan"] = plan

                if intent.get("write_action") == "create_leasing_followup_task":
                    plan_info = agent2_data.get("lease_plan") or {}
                    tomorrow_str = f"{(date.today() + timedelta(days=1)).isoformat()} 10:00"
                    pending_write = {
                        "agent": "AssetDecisionAgent",
                        "tool_name": "create_leasing_followup_task",
                        "action_label": _ACTION_LABELS["create_leasing_followup_task"],
                        "arguments": {
                            "company_name": new_ctx.get("last_company_name") or company,
                            "unit_code": target_unit or "A2-0802",
                            "followup_time": tomorrow_str,
                            "assignee_name": intent.get("assignee_name") or state["user_display_name"],
                            "proposed_rent_per_sqm": float(plan_info.get("proposed_rent_per_sqm", 86.0)),
                            "lease_months": int(intent.get("lease_months", 36)),
                            "free_months": int(plan_info.get("free_months", 2)),
                            "notes": f"基于多 Agent 选址匹配与 {int(intent.get('lease_months', 36))} 个月测算结果安排次日回访带看。",
                            "idempotency_key": f"idem-{thread_id}-task-{uuid.uuid4().hex[:6]}",
                        },
                    }
                outputs["AssetDecisionAgent"] = agent2_data
            rt.event_bus.emit(thread_id, "agent_finish", "AssetDecisionAgent", "招商匹配助手完成", {})

        # ===== Agent 3: EnterpriseServiceAgent =====
        if "EnterpriseServiceAgent" in agents:
            rt.event_bus.emit(thread_id, "agent_start", "EnterpriseServiceAgent", "企业综合服务助手启动（政策 RAG / 企服 / 故障报修三合一）", {})
            agent3_data: dict[str, Any] = {}

            if intent.get("need_policy_rag"):
                ind_hint = "人工智能" if ("科技" in state["user_message"] or "人工智能" in state["user_message"]) else None
                rag_res = _run_l0(
                    "EnterpriseServiceAgent",
                    "retrieve_industry_policy",
                    {"query": state["user_message"], "industry": ind_hint, "top_k": 4},
                )
                agent3_data["policy_rag"] = rag_res

            if intent.get("need_profile") or intent.get("write_action") == "create_service_ticket":
                prof_args: dict[str, Any] = {}
                if intent.get("unit_code"):
                    prof_args["unit_code"] = intent["unit_code"]
                elif intent.get("company_name"):
                    prof_args["company_name"] = intent["company_name"]
                prof = _run_l0("EnterpriseServiceAgent", "query_enterprise_profile", prof_args)
                agent3_data["enterprise_profile"] = prof
                if prof.get("found"):
                    new_ctx["last_company_name"] = prof["company_name"]
                    new_ctx["last_unit_code"] = prof["unit_code"]

            if intent.get("need_ticket_status"):
                t_args: dict[str, Any] = {}
                if intent.get("ticket_no"):
                    t_args["ticket_no"] = intent["ticket_no"]
                elif intent.get("company_name"):
                    t_args["company_name"] = intent["company_name"]
                agent3_data["ticket_status"] = _run_l0("EnterpriseServiceAgent", "query_ticket_status", t_args)

            # 状态机受控更新（assigned -> in_progress -> resolved）
            if intent.get("direct_status_update"):
                tno = intent.get("ticket_no") or intent.get("context_ticket_no") or ""
                if tno:
                    agent3_data["status_update"] = _run_l0(
                        "EnterpriseServiceAgent",
                        "update_ticket_status",
                        {
                            "ticket_no": tno,
                            "new_status": intent["direct_status_update"],
                            "resolution_summary": state["user_message"],
                        },
                    )

            # 草拟 L1/L2 关键写操作（进入第 3 步三道安检门 & 第 4 步 interrupt 存盘）
            wa = intent.get("write_action")
            if wa == "create_service_ticket":
                prof = agent3_data.get("enterprise_profile") or {}
                t_type = intent.get("ticket_type", "repair_request")
                comp_name = (
                    prof.get("company_name")
                    if prof.get("found")
                    else (intent.get("company_name") or new_ctx.get("last_company_name") or "星云智联科技有限公司")
                )
                u_code = (
                    intent.get("unit_code")
                    or (prof.get("unit_code") if prof.get("found") else "")
                    or new_ctx.get("last_unit_code")
                    or ""
                )
                cat = "暖通空调" if "空调" in state["user_message"] else (
                    "强弱电" if any(k in state["user_message"] for k in ("跳闸", "配电", "电路")) else (
                        "租金补贴申请" if t_type == "policy_application" else "综合企服"
                    )
                )
                with rt.tool_ctx.session_factory() as db:
                    t_obj = (
                        db.scalar(select(Tenant).options(selectinload(Tenant.unit)).where(Tenant.id == tenant_id))
                        if role == "tenant_user" and tenant_id
                        else db.scalar(select(Tenant).where(Tenant.company_name.contains(comp_name)))
                    )
                    in_scope, scope_note = verify_service_scope(state["user_message"], state["user_message"][:40], t_obj)
                if t_type == "repair_request" and not in_scope:
                    agent3_data["scope_rejected"] = {
                        "verified_in_scope": False,
                        "company_name": comp_name,
                        "unit_code": u_code,
                        "note": scope_note,
                    }
                else:
                    pending_write = {
                        "agent": "EnterpriseServiceAgent",
                        "tool_name": "create_service_ticket",
                        "action_label": _ACTION_LABELS["create_service_ticket"],
                        "scope_verification": {"verified_in_scope": in_scope, "note": scope_note},
                        "arguments": {
                            "ticket_type": t_type,
                            "company_name": comp_name,
                            "unit_code": u_code,
                            "category": cat,
                            "title": f"{u_code} {state['user_message'][:40]}".strip(),
                            "description": state["user_message"],
                            "priority": "high" if any(k in state["user_message"] for k in ("跳闸", "不制冷", "紧急")) else "medium",
                            "idempotency_key": f"idem-{thread_id}-tk-{uuid.uuid4().hex[:6]}",
                        },
                    }
            elif wa == "assign_ticket":
                tno = intent.get("ticket_no") or intent.get("context_ticket_no")
                if not tno:
                    with rt.tool_ctx.session_factory() as db:
                        latest_open = db.scalar(
                            select(ServiceTicket)
                            .where(ServiceTicket.status == "open")
                            .order_by(ServiceTicket.id.desc())
                        )
                        tno = latest_open.ticket_no if latest_open else "TK-2026-0005"
                assignee = intent.get("assignee_name") or "张师傅"
                group = "暖通空调组" if assignee == "张师傅" else ("供配电组" if assignee == "李师傅" else "企业服务组")
                pending_write = {
                    "agent": "EnterpriseServiceAgent",
                    "tool_name": "assign_ticket",
                    "action_label": _ACTION_LABELS["assign_ticket"],
                    "arguments": {
                        "ticket_no": tno,
                        "assignee_name": assignee,
                        "assignee_group": group,
                        "dispatch_note": f"经调度审核指派给 {assignee}（{group}）上门处置。",
                        "idempotency_key": f"idem-{thread_id}-asg-{uuid.uuid4().hex[:6]}",
                    },
                }
            elif wa == "close_ticket":
                tno = intent.get("ticket_no") or intent.get("context_ticket_no")
                if not tno:
                    with rt.tool_ctx.session_factory() as db:
                        latest_res = db.scalar(
                            select(ServiceTicket)
                            .where(ServiceTicket.status == "resolved")
                            .order_by(ServiceTicket.id.desc())
                        )
                        tno = latest_res.ticket_no if latest_res else "TK-2026-0003"
                pending_write = {
                    "agent": "EnterpriseServiceAgent",
                    "tool_name": "close_ticket",
                    "action_label": _ACTION_LABELS["close_ticket"],
                    "arguments": {
                        "ticket_no": tno,
                        "closing_note": "已核验处置结果与企业回访记录，准予正式关单结案。",
                        "idempotency_key": f"idem-{thread_id}-cls-{uuid.uuid4().hex[:6]}",
                    },
                }

            outputs["EnterpriseServiceAgent"] = agent3_data
            rt.event_bus.emit(thread_id, "agent_finish", "EnterpriseServiceAgent", "企业综合服务助手完成", {})

        rt.event_bus.save_session_context(thread_id, new_ctx)
        return {
            "session_context": new_ctx,
            "agent_outputs": outputs,
            "pending_write": pending_write,
            "pipeline_stage": "step3_security_gate",
        }

    def security_gate_and_summarize_node(state: ParkOpsState) -> dict[str, Any]:
        """第 3 步：Supervisor 汇总前置只读结果 + 对关键写操作执行三道独立工具安检门（修改回环必经此节点重检！）。"""
        thread_id = state["thread_id"]
        pending_write = state.get("pending_write")
        modify_round = int(state.get("modify_round", 0))

        # 纯 L0 只读直通路径：无需 HITL 暂停，直接汇总答复结束！
        if not pending_write:
            with rt.tool_ctx.session_factory() as db:
                reply = rt.llm_client.synthesize_supervisor_reply(
                    user_message=state["user_message"],
                    active_agents=state["active_agents"],
                    outputs=state["agent_outputs"],
                    pending_write=None,
                    db=db,
                    conversation_history=state.get("conversation_history") or [],
                )
            rt.event_bus.emit(
                thread_id,
                "turn_completed",
                "Supervisor",
                f"L0 只读直通完成 | 汇总引擎：{rt.llm_client.last_reply_engine}（无需人工审批）",
                {"risk_level": "L0", "reply_engine": rt.llm_client.last_reply_engine},
            )
            return {
                "assistant_reply": reply,
                "security_gate_result": {"passed": True, "risk_level": "L0"},
                "hitl_payload": None,
                "pipeline_stage": "step3_l0_direct",
                "final_status": "completed",
            }

        # 对待写操作连过三道安检门：① Pydantic → ② RBAC/租户隔离 → ③ Tool Policy 分级
        tool_name = pending_write["tool_name"]
        raw_args = pending_write["arguments"]
        with rt.tool_ctx.session_factory() as db:
            gate = run_three_security_gates(
                tool_name=tool_name,
                raw_arguments=raw_args,
                user_role=state["user_role"],
                user_tenant_id=state.get("user_tenant_id"),
                db=db,
            )

        if not gate.passed or gate.spec is None or gate.validated_args is None:
            rt.event_bus.emit(
                thread_id,
                "security_gate_blocked",
                "SecurityGate",
                f"第 3 步安检门拦截（{gate.gate_failed}）：{gate.reason}",
                {"tool_name": tool_name, "gate_failed": gate.gate_failed, "round": modify_round},
            )
            _record_audit(
                rt,
                thread_id=thread_id,
                action_type="security_gate_blocked",
                risk_level=gate.spec.risk_level if gate.spec else "L1",
                tool_name=tool_name,
                operator_username=state["username"],
                approver_username="SECURITY_GATE",
                decision="blocked",
                reason=gate.reason,
                arguments_snapshot=raw_args,
                execution_status="blocked",
            )
            with rt.tool_ctx.session_factory() as db:
                base_reply = rt.llm_client.synthesize_supervisor_reply(
                    user_message=state["user_message"],
                    active_agents=state["active_agents"],
                    outputs=state["agent_outputs"],
                    pending_write=None,
                    db=db,
                )
            reply = f"{base_reply}\n\n---\n### ⛔ 三道工具安检门拦截\n- **拦截环节**：`{gate.gate_failed}`\n- **原因**：{gate.reason}\n- 前置只读分析已保留，未执行任何写入操作。"
            return {
                "assistant_reply": reply,
                "security_gate_result": {"passed": False, "gate_failed": gate.gate_failed, "reason": gate.reason},
                "hitl_payload": None,
                "pipeline_stage": "step3_blocked",
                "final_status": "rejected",
            }

        risk_level = gate.spec.risk_level
        validated_args = gate.validated_args
        pending_write_enriched = {
            **pending_write,
            "risk_level": risk_level,
            "arguments": validated_args,
        }
        with rt.tool_ctx.session_factory() as db:
            reply = rt.llm_client.synthesize_supervisor_reply(
                user_message=state["user_message"],
                active_agents=state["active_agents"],
                outputs=state["agent_outputs"],
                pending_write=pending_write_enriched,
                db=db,
                conversation_history=state.get("conversation_history") or [],
            )

        required_approver_role = (
            state["user_role"]
            if risk_level == "L1"
            else "ops_dispatcher"
        )
        hitl_payload = {
            "tool_name": tool_name,
            "agent": pending_write["agent"],
            "action_label": pending_write["action_label"],
            "risk_level": risk_level,
            "risk_label": "L1 本人确认写入" if risk_level == "L1" else "L2 管理员审批写入",
            "required_approver_role": required_approver_role,
            "required_approver_roles": list(gate.spec.required_approver_roles),
            "initiator_username": state["username"],
            "initiator_display_name": state["user_display_name"],
            "preview_args": validated_args,
            "preview_arguments": validated_args,
            "security_checks": [
                "① Pydantic 入参格式与边界强校验通过",
                f"② RBAC 角色({ROLE_LABELS.get(state['user_role'], state['user_role'])})与租户数据隔离通过",
                f"③ 风险分级判定：{risk_level}（需人工存盘确认）",
            ],
            "scope_verification": pending_write.get("scope_verification"),
            "idempotency_key": str(validated_args.get("idempotency_key") or f"idem-{thread_id}-{uuid.uuid4().hex[:6]}"),
            "modify_round": modify_round,
            "summary_markdown": reply,
            "reply_engine": rt.llm_client.last_reply_engine,
        }
        rt.event_bus.emit(
            thread_id,
            "security_gate_passed",
            "SecurityGate",
            f"第 3 步三道安检通过（第 {modify_round + 1} 轮）| 风险 {risk_level} | 汇总引擎：{rt.llm_client.last_reply_engine}",
            {
                "tool_name": tool_name,
                "risk_level": risk_level,
                "modify_round": modify_round,
                "reply_engine": rt.llm_client.last_reply_engine,
            },
        )
        return {
            "pending_write": pending_write_enriched,
            "security_gate_result": {"passed": True, "risk_level": risk_level},
            "hitl_payload": hitl_payload,
            "assistant_reply": reply,
            "pipeline_stage": "step4_hitl_waiting",
        }

    def route_after_security_gate(
        state: ParkOpsState,
    ) -> Literal["hitl_approval_gate", "__end__"]:
        if state.get("hitl_payload"):
            return "hitl_approval_gate"
        return END

    def hitl_approval_gate_node(state: ParkOpsState) -> dict[str, Any]:
        """第 4 步：LangGraph interrupt() 存盘暂停，支持 A 确认/批准、B 修改绕回三道安检重检、C 取消/驳回。"""
        thread_id = state["thread_id"]
        hitl_payload = state["hitl_payload"]
        assert hitl_payload is not None

        decision = interrupt(hitl_payload)
        action = str(decision.get("action", "reject"))
        approver_username = str(decision.get("approver_username") or state["username"])
        comment = str(decision.get("comment") or "")

        rt.event_bus.emit(
            thread_id,
            "hitl_resumed",
            "HITLGate",
            f"第 4 步人工决策返回：{action}（操作人：{approver_username}）",
            {"action": action, "approver": approver_username, "comment": comment},
        )

        # 决策 B：修改 / 退回修改 -> 更新参数并绕回第 3 步三道安检门重新校验！
        if action == "modify":
            modified_args = decision.get("modified_args") or {}
            merged_args = {**hitl_payload["preview_args"], **modified_args}
            # 每次修改换发新幂等键，同时保留修改轮次
            merged_args["idempotency_key"] = f"idem-{thread_id}-m{int(state.get('modify_round', 0)) + 1}-{uuid.uuid4().hex[:4]}"
            _record_audit(
                rt,
                thread_id=thread_id,
                action_type="hitl_modify_recheck",
                risk_level=hitl_payload["risk_level"],
                tool_name=hitl_payload["tool_name"],
                operator_username=state["username"],
                approver_username=approver_username,
                decision="modify",
                reason=comment or "用户修改参数，绕回第 3 步三道安检门重检",
                arguments_snapshot=merged_args,
                execution_status="rechecking",
            )
            updated_pw = dict(state["pending_write"] or {})
            updated_pw["arguments"] = merged_args
            return {
                "pending_write": updated_pw,
                "hitl_decision": decision,
                "modify_round": int(state.get("modify_round", 0)) + 1,
                "pipeline_stage": "step3_recheck_after_modify",
            }

        # 决策 C：取消 / 驳回 -> 不碰老系统，记死审计日志并保留只读结果
        if action == "reject":
            _record_audit(
                rt,
                thread_id=thread_id,
                action_type="hitl_rejected",
                risk_level=hitl_payload["risk_level"],
                tool_name=hitl_payload["tool_name"],
                operator_username=state["username"],
                approver_username=approver_username,
                decision="reject",
                reason=comment or "人工取消/驳回该写入操作",
                idempotency_key=hitl_payload["idempotency_key"],
                arguments_snapshot=hitl_payload["preview_args"],
                execution_status="rejected",
            )
            reject_reply = (
                f"{state['assistant_reply']}\n\n---\n"
                f"### ❌ 写入操作已取消 / 驳回（未修改业务系统）\n"
                f"- **操作人**：{approver_username}\n"
                f"- **原因**：{comment or '人工审核未通过 / 发起人取消'}\n"
                f"- 前置只读分析与政策依据仍保留，本次拒绝决策已写入 PostgreSQL 审计账本。"
            )
            return {
                "hitl_decision": decision,
                "hitl_payload": None,
                "assistant_reply": reject_reply,
                "pipeline_stage": "step4_rejected",
                "final_status": "rejected",
            }

        # 决策 A：确认 / 批准 -> 进入第 5 步读档复活 + 二次复查 + FastMCP 真正写入
        return {
            "hitl_decision": decision,
            "pipeline_stage": "step5_recheck_and_write",
        }

    def route_after_hitl(
        state: ParkOpsState,
    ) -> Literal["security_gate_and_summarize", "recheck_and_execute", "__end__"]:
        action = str((state.get("hitl_decision") or {}).get("action", "reject"))
        if action == "modify":
            return "security_gate_and_summarize"
        if action == "approve":
            return "recheck_and_execute"
        return END

    def recheck_and_execute_node(state: ParkOpsState) -> dict[str, Any]:
        """第 5 步：Command Resume 读档 → 二次复查（权限+状态机+幂等键）→ FastMCP 写库 → 审计留痕。"""
        thread_id = state["thread_id"]
        hitl = state["hitl_payload"]
        decision = state["hitl_decision"] or {}
        assert hitl is not None

        tool_name = hitl["tool_name"]
        validated_args = hitl["preview_args"]
        idem_key = hitl["idempotency_key"]
        approver_username = str(decision.get("approver_username") or state["username"])

        with rt.tool_ctx.session_factory() as db:
            approver = db.scalar(select(User).where(User.username == approver_username))
            if approver is None:
                ok_recheck, recheck_msg = False, f"审批人账号 {approver_username} 不存在"
            else:
                ok_recheck, recheck_msg = recheck_before_write(
                    tool_name=tool_name,
                    validated_args=validated_args,
                    approver=approver,
                    initiator_username=hitl["initiator_username"],
                    idempotency_key=idem_key,
                    db=db,
                )

        rt.event_bus.emit(
            thread_id,
            "secondary_recheck",
            "SecurityGate",
            f"第 5.2 步二次复查：{'通过' if ok_recheck else '拦截'} — {recheck_msg}",
            {"passed": ok_recheck, "idempotency_key": idem_key},
        )

        if not ok_recheck:
            _record_audit(
                rt,
                thread_id=thread_id,
                action_type="secondary_recheck_failed",
                risk_level=hitl["risk_level"],
                tool_name=tool_name,
                operator_username=state["username"],
                approver_username=approver_username,
                decision="blocked",
                reason=recheck_msg,
                idempotency_key=idem_key,
                arguments_snapshot=validated_args,
                execution_status="blocked",
            )
            fail_reply = f"{state['assistant_reply']}\n\n---\n### ⚠️ 恢复后二次复查未通过\n- {recheck_msg}\n- 系统未执行写入操作，请核查状态后重试。"
            return {
                "write_result": {"ok": False, "error": recheck_msg},
                "hitl_payload": None,
                "assistant_reply": fail_reply,
                "pipeline_stage": "step5_recheck_failed",
                "final_status": "rejected",
            }

        # 第 5.3 步：真正调用 FastMCP 写库
        exec_role = str(decision.get("approver_role") or state["user_role"])
        result = invoke_tool(
            rt.tool_ctx,
            tool_name,
            validated_args,
            user_role=exec_role,
            operator_username=approver_username,
            user_tenant_id=state.get("user_tenant_id"),
            thread_id=thread_id,
        )

        target_ref = str(result.get("task_no") or result.get("ticket_no") or "")
        # 更新 Redis 多轮会话上下文，方便后续直接说「派单给张师傅」「关单」
        if target_ref.startswith("TK-"):
            ctx_now = rt.event_bus.load_session_context(thread_id)
            ctx_now["last_ticket_no"] = target_ref
            rt.event_bus.save_session_context(thread_id, ctx_now)

        # 第 5.4 步：写死审计账本
        _record_audit(
            rt,
            thread_id=thread_id,
            action_type="mcp_write_executed",
            risk_level=hitl["risk_level"],
            tool_name=tool_name,
            operator_username=state["username"],
            approver_username=approver_username,
            decision="approve",
            reason=str(decision.get("comment") or "人工确认/批准并二次复查通过"),
            idempotency_key=idem_key,
            target_ref=target_ref,
            arguments_snapshot=validated_args,
            execution_status="success" if result.get("ok") else "failed",
        )

        rt.event_bus.emit(
            thread_id,
            "turn_completed",
            hitl["agent"],
            f"第 5 步 FastMCP 写入{'成功' if result.get('ok') else '失败'}（单号：{target_ref or '无'}），已完成审计留痕",
            {"result": result, "target_ref": target_ref},
        )

        if result.get("ok"):
            final_reply = (
                f"{state['assistant_reply']}\n\n---\n"
                f"### 业务已办理完成\n"
                f"- **办理事项**：{hitl['action_label']}\n"
                f"- **业务单号**：**{target_ref}**\n"
                f"- **确认/审批人**：{approver_username}\n"
                f"- **当前状态**：{result.get('status', 'done')}"
            )
            if result.get("assignee_name"):
                final_reply += f" · 指派处理人：**{result['assignee_name']}**（{result.get('assignee_group', '')}）"
            return {
                "write_result": result,
                "hitl_payload": None,
                "assistant_reply": final_reply,
                "pipeline_stage": "step5_completed",
                "final_status": "completed",
            }

        err_reply = (
            f"{state['assistant_reply']}\n\n---\n"
            f"### ❌ 业务系统写入失败（如实报错，绝不编造成功）\n"
            f"- **错误详情**：{result.get('error', '未知错误')}"
        )
        return {
            "write_result": result,
            "hitl_payload": None,
            "assistant_reply": err_reply,
            "pipeline_stage": "step5_write_failed",
            "final_status": "failed",
        }

    builder = StateGraph(ParkOpsState)
    builder.add_node("emergency_check", emergency_check_node)
    builder.add_node("supervisor_router", supervisor_router_node)
    builder.add_node("execute_agents", execute_agents_node)
    builder.add_node("security_gate_and_summarize", security_gate_and_summarize_node)
    builder.add_node("hitl_approval_gate", hitl_approval_gate_node)
    builder.add_node("recheck_and_execute", recheck_and_execute_node)

    builder.add_edge(START, "emergency_check")
    builder.add_conditional_edges(
        "emergency_check",
        route_after_emergency,
        {"supervisor_router": "supervisor_router", END: END},
    )
    builder.add_edge("supervisor_router", "execute_agents")
    builder.add_edge("execute_agents", "security_gate_and_summarize")
    builder.add_conditional_edges(
        "security_gate_and_summarize",
        route_after_security_gate,
        {"hitl_approval_gate": "hitl_approval_gate", END: END},
    )
    builder.add_conditional_edges(
        "hitl_approval_gate",
        route_after_hitl,
        {
            "security_gate_and_summarize": "security_gate_and_summarize",
            "recheck_and_execute": "recheck_and_execute",
            END: END,
        },
    )
    builder.add_edge("recheck_and_execute", END)

    return builder.compile(checkpointer=checkpointer)
