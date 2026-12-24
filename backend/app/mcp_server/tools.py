"""园区智营罗盘（ParkOps Agent）15 个标准 FastMCP 业务工具实现与 tool_call_logs 持久化。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.api.routes_park import get_effective_runtime_config
from app.core.config import Settings
from app.db.models import (
    Building,
    Lead,
    LeasingFollowupTask,
    ServiceTicket,
    Tenant,
    ToolCallLog,
    Unit,
)
from app.mcp_server.registry import MCPToolRegistry
from app.mcp_server.security_gate import (
    ALLOWED_TICKET_TRANSITIONS,
    TOOL_POLICIES,
    run_three_security_gates,
)
from app.services.policy_rag import PolicyRAGService

logger = logging.getLogger(__name__)


@dataclass
class ParkToolContext:
    """15 个 FastMCP 工具的统一运行上下文。"""

    settings: Settings
    session_factory: sessionmaker[Session]
    rag_service: PolicyRAGService
    registry: MCPToolRegistry
    redis_client: redis.Redis | None = None

    @contextmanager
    def distributed_lock(self, key: str, ttl_seconds: int = 15) -> Iterator[bool]:
        if self.redis_client is None:
            yield True
            return
        token = uuid.uuid4().hex
        acquired = False
        try:
            acquired = bool(self.redis_client.set(key, token, nx=True, ex=ttl_seconds))
        except Exception:
            yield True
            return
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    if self.redis_client.get(key) == token.encode("utf-8"):
                        self.redis_client.delete(key)
                except Exception:
                    pass


def _persist_tool_log(
    ctx: ParkToolContext,
    *,
    thread_id: str,
    agent_name: str,
    tool_name: str,
    risk_level: str,
    operator_username: str,
    operator_role: str,
    arguments: dict[str, Any],
    result_summary: str,
    status_val: str,
    latency_ms: float,
) -> None:
    try:
        with ctx.session_factory() as db:
            db.add(
                ToolCallLog(
                    thread_id=thread_id,
                    agent_name=agent_name,
                    tool_name=tool_name,
                    risk_level=risk_level,
                    operator_username=operator_username,
                    operator_role=operator_role,
                    arguments_json=arguments,
                    result_summary=result_summary[:600],
                    status=status_val,
                    latency_ms=latency_ms,
                )
            )
            db.commit()
    except Exception as exc:
        logger.debug("记录 tool_call_logs 忽略异常: %s", exc)


# ==================== 15 个工具底层确定性执行逻辑 ====================


def _exec_query_park_kpis(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    units = db.scalars(select(Unit).options(selectinload(Unit.building))).all()
    tenants = db.scalars(select(Tenant)).all()
    tickets = db.scalars(select(ServiceTicket)).all()
    leads = db.scalars(select(Lead)).all()

    total_area = sum(u.area_sqm for u in units)
    leased_area = sum(u.area_sqm for u in units if u.status == "leased")
    vacant_units = [u for u in units if u.status == "available"]
    vacant_area = sum(u.area_sqm for u in vacant_units)
    occ_rate = round((leased_area / total_area) * 100.0, 1) if total_area else 0.0

    return {
        "park_name": "星河智谷产业园",
        "total_buildings": len({u.building_id for u in units}),
        "total_units": len(units),
        "leased_units": sum(1 for u in units if u.status == "leased"),
        "vacant_units": len(vacant_units),
        "vacant_over_30d_units": sum(1 for u in vacant_units if u.vacant_days > 30),
        "total_area_sqm": round(total_area, 1),
        "leased_area_sqm": round(leased_area, 1),
        "vacant_area_sqm": round(vacant_area, 1),
        "occupancy_rate_pct": occ_rate,
        "vacancy_rate_pct": round(100.0 - occ_rate, 1),
        "enterprise_count": len(tenants),
        "monthly_rent_revenue_wan": round(sum(t.monthly_rent for t in tenants) / 10_000.0, 2),
        "active_leads_count": len(leads),
        "open_tickets_count": sum(1 for tk in tickets if tk.status not in ("closed", "cancelled")),
    }


def _exec_query_occupancy_statistics(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    b_code = args.get("building_code")
    min_days = int(args.get("min_vacant_days", 0))
    buildings = db.scalars(select(Building).order_by(Building.code.asc())).all()
    if b_code:
        buildings = [b for b in buildings if b.code.upper() == b_code.upper()]
    units = db.scalars(select(Unit)).all()

    stats: list[dict[str, Any]] = []
    for b in buildings:
        b_units = [u for u in units if u.building_id == b.id]
        total_area = sum(u.area_sqm for u in b_units)
        leased_area = sum(u.area_sqm for u in b_units if u.status == "leased")
        vacant = [u for u in b_units if u.status == "available" and u.vacant_days >= min_days]
        stats.append(
            {
                "building_code": b.code,
                "building_name": b.name,
                "building_type": b.building_type,
                "total_units": len(b_units),
                "occupancy_rate_pct": round((leased_area / total_area) * 100.0, 1) if total_area else 0.0,
                "matched_vacant_count": len(vacant),
                "matched_vacant_area_sqm": round(sum(u.area_sqm for u in vacant), 1),
                "longest_vacant_days": max((u.vacant_days for u in vacant), default=0),
                "vacant_unit_codes": [u.unit_code for u in vacant],
            }
        )
    return {"min_vacant_days": min_days, "buildings": stats}


def _exec_query_enterprise_distribution(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    industry_filter = args.get("industry")
    tenants = db.scalars(select(Tenant)).all()
    if industry_filter:
        tenants = [t for t in tenants if industry_filter in t.industry]
    ind_cnt = Counter(t.industry for t in tenants)
    qual_cnt: Counter[str] = Counter()
    for t in tenants:
        for q in t.qualifications or []:
            qual_cnt[q] += 1
    return {
        "total_enterprises": len(tenants),
        "total_headcount": sum(t.headcount for t in tenants),
        "total_annual_revenue_wan": round(sum(t.annual_revenue_wan for t in tenants), 1),
        "total_tax_contribution_wan": round(sum(t.tax_contribution_wan for t in tenants), 1),
        "by_industry": [{"industry": k, "count": v} for k, v in ind_cnt.most_common()],
        "by_qualification": [{"qualification": k, "count": v} for k, v in qual_cnt.most_common()],
    }


def _exec_query_vacant_spaces(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    b_type = args.get("building_type")
    industry = args.get("industry")
    min_area = float(args.get("min_area_sqm", 0.0))
    max_area = args.get("max_area_sqm")
    min_vacant_days = int(args.get("min_vacant_days", 0))
    max_budget = args.get("max_budget_per_sqm")

    units = db.scalars(
        select(Unit)
        .options(selectinload(Unit.building))
        .where(Unit.status == "available")
        .order_by(Unit.vacant_days.desc())
    ).all()

    matched: list[dict[str, Any]] = []
    for u in units:
        b = u.building
        if u.area_sqm < min_area:
            continue
        if max_area is not None and u.area_sqm > float(max_area):
            continue
        if u.vacant_days < min_vacant_days:
            continue
        if b_type and b_type not in b.building_type:
            continue
        if industry:
            allowed = b.allowed_industries or []
            is_tech = industry in ("科技", "科技企业") and any(
                k in allowed for k in ("人工智能", "软件信息", "集成电路", "光电传感")
            )
            if not is_tech and not any(industry in item or item in industry for item in allowed):
                continue
        if max_budget is not None and u.floor_rent_per_sqm > float(max_budget):
            continue
        matched.append(
            {
                "unit_id": u.id,
                "unit_code": u.unit_code,
                "building_code": b.code,
                "building_name": b.name,
                "building_type": b.building_type,
                "floor": u.floor,
                "area_sqm": u.area_sqm,
                "floor_height_m": u.floor_height_m,
                "load_kn": u.load_kn,
                "list_rent_per_sqm": u.list_rent_per_sqm,
                "floor_rent_per_sqm": u.floor_rent_per_sqm,
                "property_fee_per_sqm": b.property_fee_per_sqm,
                "vacant_days": u.vacant_days,
                "allowed_industries": b.allowed_industries or [],
                "tags": u.tags or [],
            }
        )
    return {"count": len(matched), "spaces": matched[:10]}


def _exec_query_enterprise_requirements(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    kw = (args.get("company_keyword") or "").strip()
    ind = (args.get("industry") or "").strip()
    st = (args.get("status") or "").strip()

    leads = db.scalars(select(Lead).order_by(Lead.id.asc())).all()
    filtered = []
    for ld in leads:
        if kw and kw not in ld.company_name:
            continue
        if ind and ind not in ld.industry:
            continue
        if st and ld.status != st:
            continue
        filtered.append(
            {
                "lead_id": ld.id,
                "company_name": ld.company_name,
                "industry": ld.industry,
                "contact_name": ld.contact_name,
                "required_area_sqm": ld.required_area_sqm,
                "budget_per_sqm": ld.budget_per_sqm,
                "desired_lease_months": ld.desired_lease_months,
                "qualifications": ld.qualifications or [],
                "special_requirements": ld.special_requirements,
                "status": ld.status,
            }
        )
    return {"count": len(filtered), "requirements": filtered[:20]}


def _exec_match_enterprise_to_space(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    company_name = args["company_name"]
    lead = db.scalar(select(Lead).where(Lead.company_name.contains(company_name)))
    req_area = float(args.get("required_area_sqm") or (lead.required_area_sqm if lead else 600.0))
    budget = float(args.get("budget_per_sqm") or (lead.budget_per_sqm if lead else 90.0))
    industry = args.get("industry") or (lead.industry if lead else "人工智能")
    min_h = lead.min_floor_height_m if lead else 3.5
    min_l = lead.min_load_kn if lead else 3.0
    min_vacant = int(args.get("min_vacant_days", 0))

    units = db.scalars(
        select(Unit)
        .options(selectinload(Unit.building))
        .where(Unit.status == "available")
        .order_by(Unit.vacant_days.desc())
    ).all()

    scored: list[dict[str, Any]] = []
    for u in units:
        b = u.building
        if u.vacant_days < min_vacant:
            continue
        if u.floor_height_m < min_h or u.load_kn < min_l:
            continue
        ratio = u.area_sqm / max(req_area, 1.0)
        if ratio < 0.65 or ratio > 2.2:
            continue
        allowed = b.allowed_industries or []
        ind_fit = (
            industry in ("科技", "科技企业")
            and any(k in allowed for k in ("人工智能", "软件信息", "集成电路"))
        ) or any(industry in item or item in industry for item in allowed)
        if not ind_fit:
            continue

        area_score = max(12.0, 42.0 - abs(ratio - 1.03) * 30.0)
        budget_score = 30.0 if budget >= u.list_rent_per_sqm else (26.0 if budget >= u.floor_rent_per_sqm else 14.0)
        vacant_bonus = 18.0 if u.vacant_days >= 30 else 12.0
        total = round(min(99.5, area_score + budget_score + vacant_bonus + 8.0), 1)
        reasons = [
            f"面积 {u.area_sqm:.0f}㎡ 与需求 {req_area:.0f}㎡ 贴合度高",
            f"预算 {budget:.0f}元/㎡ 处于可议价区间（底价 {u.floor_rent_per_sqm:.0f}元）"
            if budget >= u.floor_rent_per_sqm
            else f"预算低于底价 {u.floor_rent_per_sqm:.0f}元",
            f"已空置 {u.vacant_days} 天，去化优先级高" if u.vacant_days >= 30 else "优质现房",
        ]
        scored.append(
            {
                "unit_id": u.id,
                "unit_code": u.unit_code,
                "building_name": b.name,
                "building_type": b.building_type,
                "area_sqm": u.area_sqm,
                "list_rent_per_sqm": u.list_rent_per_sqm,
                "floor_rent_per_sqm": u.floor_rent_per_sqm,
                "property_fee_per_sqm": b.property_fee_per_sqm,
                "vacant_days": u.vacant_days,
                "match_score": total,
                "reasons": reasons,
                "tags": u.tags or [],
            }
        )

    scored.sort(key=lambda x: x["match_score"], reverse=True)
    return {
        "company_name": lead.company_name if lead else company_name,
        "industry": industry,
        "required_area_sqm": req_area,
        "budget_per_sqm": budget,
        "matched_count": len(scored),
        "recommendations": scored[:5],
    }


def _exec_calculate_lease_plan(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    unit = db.scalar(
        select(Unit)
        .options(selectinload(Unit.building))
        .where(Unit.unit_code == args["unit_code"])
    )
    if unit is None:
        return {"ok": False, "error": f"未找到房源 {args['unit_code']}"}
    b = unit.building
    lease_months = int(args.get("lease_months", 36))
    free_months = int(args.get("free_months", 1))
    # 空置超 30 天科技房源默认叠加 1 个月免租测算建议
    if unit.vacant_days >= 30 and free_months < 2:
        free_months = 2
    quoted_rent = (
        round(float(args["proposed_rent_per_sqm"]), 2)
        if args.get("proposed_rent_per_sqm") is not None
        else round(max(unit.floor_rent_per_sqm, unit.list_rent_per_sqm * 0.94), 2)
    )
    monthly_rent = round(unit.area_sqm * quoted_rent, 2)
    monthly_prop = round(unit.area_sqm * b.property_fee_per_sqm, 2)
    billable_months = max(0, lease_months - free_months)
    total_rent_yuan = round(monthly_rent * billable_months, 2)
    total_prop_yuan = round(monthly_prop * lease_months, 2)
    total_gross_wan = round((total_rent_yuan + total_prop_yuan) / 10_000.0, 2)
    first_year_rent_wan = round((monthly_rent * max(0, 12 - free_months)) / 10_000.0, 2)
    est_subsidy_wan = (
        round(min(60.0, first_year_rent_wan * 0.30), 2)
        if args.get("apply_subsidy_estimate", True)
        else 0.0
    )
    total_net_wan = round(max(0.0, total_gross_wan - est_subsidy_wan), 2)
    deposit_yuan = round((monthly_rent + monthly_prop) * 2.0, 2)

    return {
        "ok": True,
        "unit_code": unit.unit_code,
        "building_name": b.name,
        "area_sqm": unit.area_sqm,
        "lease_months": lease_months,
        "free_months": free_months,
        "list_rent_per_sqm": unit.list_rent_per_sqm,
        "floor_rent_per_sqm": unit.floor_rent_per_sqm,
        "proposed_rent_per_sqm": quoted_rent,
        "monthly_rent_yuan": monthly_rent,
        "monthly_property_fee_yuan": monthly_prop,
        "deposit_yuan": deposit_yuan,
        "total_gross_wan": total_gross_wan,
        "estimated_first_year_subsidy_wan": est_subsidy_wan,
        "total_net_cost_wan": total_net_wan,
        "disclaimer": "本结果仅为辅助决策测算草稿，不构成正式合同报价或政府补贴资格认定。",
    }


def _exec_create_leasing_followup_task(
    db: Session,
    args: dict[str, Any],
    operator_username: str,
) -> dict[str, Any]:
    idem = args.get("idempotency_key")
    if idem:
        existing = db.scalar(
            select(LeasingFollowupTask).where(LeasingFollowupTask.idempotency_key == idem)
        )
        if existing is not None:
            return {"ok": True, "idempotent_hit": True, "task_no": existing.task_no}

    lead = db.scalar(select(Lead).where(Lead.company_name.contains(args["company_name"])))
    task_no = f"LT-2026-{uuid.uuid4().hex[:4].upper()}"
    task = LeasingFollowupTask(
        task_no=task_no,
        lead_id=lead.id if lead else None,
        company_name=args["company_name"],
        unit_code=args["unit_code"],
        followup_time=args["followup_time"],
        assignee_name=args.get("assignee_name", "陈明远"),
        proposed_rent_per_sqm=float(args["proposed_rent_per_sqm"]),
        lease_months=int(args.get("lease_months", 36)),
        free_months=int(args.get("free_months", 1)),
        notes=args.get("notes", ""),
        status="scheduled",
        idempotency_key=idem,
        created_by=operator_username,
    )
    if lead is not None:
        lead.status = "following_up"
    db.add(task)
    db.commit()
    db.refresh(task)
    return {
        "ok": True,
        "task_id": task.id,
        "task_no": task.task_no,
        "company_name": task.company_name,
        "unit_code": task.unit_code,
        "followup_time": task.followup_time,
        "assignee_name": task.assignee_name,
        "status": task.status,
    }


def _exec_query_enterprise_profile(
    db: Session,
    args: dict[str, Any],
    user_role: str,
    user_tenant_id: int | None,
) -> dict[str, Any]:
    stmt = select(Tenant).options(selectinload(Tenant.unit).selectinload(Unit.building))
    if user_role == "tenant_user":
        stmt = stmt.where(Tenant.id == user_tenant_id)
    elif args.get("enterprise_id"):
        stmt = stmt.where(Tenant.id == int(args["enterprise_id"]))
    elif args.get("unit_code"):
        u = db.scalar(select(Unit).where(Unit.unit_code == args["unit_code"].upper()))
        if u is None:
            return {"found": False, "error": f"未找到单元 {args['unit_code']} 对应的入驻企业"}
        stmt = stmt.where(Tenant.unit_id == u.id)
    elif args.get("company_name"):
        stmt = stmt.where(Tenant.company_name.contains(args["company_name"]))

    tenant = db.scalar(stmt)
    if tenant is None:
        return {"found": False, "error": "未找到匹配的在园企业档案"}

    tickets = db.scalars(
        select(ServiceTicket)
        .where(ServiceTicket.enterprise_id == tenant.id)
        .order_by(ServiceTicket.id.desc())
        .limit(5)
    ).all()
    return {
        "found": True,
        "enterprise_id": tenant.id,
        "company_name": tenant.company_name,
        "industry": tenant.industry,
        "qualifications": tenant.qualifications or [],
        "contact_name": tenant.contact_name,
        "contact_phone": tenant.contact_phone,
        "unit_code": tenant.unit.unit_code,
        "building_name": tenant.unit.building.name,
        "area_sqm": tenant.unit.area_sqm,
        "lease_end_date": str(tenant.lease_end_date),
        "days_until_expiry": (tenant.lease_end_date - date.today()).days,
        "property_service_scope": tenant.property_service_scope or [],
        "property_service_excluded": tenant.property_service_excluded or [],
        "recent_tickets": [
            {"ticket_no": t.ticket_no, "ticket_type": t.ticket_type, "title": t.title, "status": t.status}
            for t in tickets
        ],
    }


def _exec_query_ticket_status(
    db: Session,
    args: dict[str, Any],
    user_role: str,
    user_tenant_id: int | None,
) -> dict[str, Any]:
    stmt = select(ServiceTicket).order_by(ServiceTicket.id.desc())
    if user_role == "tenant_user":
        stmt = stmt.where(ServiceTicket.enterprise_id == user_tenant_id)
    if args.get("ticket_no"):
        stmt = stmt.where(ServiceTicket.ticket_no == args["ticket_no"])
    if args.get("company_name"):
        stmt = stmt.where(ServiceTicket.company_name.contains(args["company_name"]))
    if args.get("ticket_type"):
        stmt = stmt.where(ServiceTicket.ticket_type == args["ticket_type"])
    if args.get("status"):
        stmt = stmt.where(ServiceTicket.status == args["status"])

    rows = db.scalars(stmt.limit(10)).all()
    return {
        "count": len(rows),
        "tickets": [
            {
                "ticket_no": r.ticket_no,
                "ticket_type": r.ticket_type,
                "company_name": r.company_name,
                "unit_code": r.unit_code,
                "title": r.title,
                "priority": r.priority,
                "status": r.status,
                "assignee_name": r.assignee_name or "待派单",
                "assignee_group": r.assignee_group,
                "sla_hours": r.sla_hours,
            }
            for r in rows
        ],
    }


def verify_service_scope(description: str, title: str, tenant: Tenant | None) -> tuple[bool, str]:
    """校验报修/服务诉求是否属于园区物业维保服务范围（如区分中央空调 vs 企业自购电脑/服务器）。"""
    text = f"{title} {description}"
    excluded_keywords = ("办公电脑", "笔记本", "打印机", "自购服务器", "自建机房", "业务服务器", "产线专机", "私有服务器")
    for kw in excluded_keywords:
        if kw in text:
            return (
                False,
                f"命中非物业维保边界（{kw} 属于企业自购/专属设备，不在园区物业免费维保范围内，仅可记录为有偿协助工单）。",
            )
    if tenant is None:
        return True, "未匹配到指定在园档案，按园区公共企业服务通道受理。"
    return True, f"已核验企业「{tenant.company_name}」在园身份及承租单元，属于园区物业/企服标准受理范围。"


def _exec_create_service_ticket(
    db: Session,
    args: dict[str, Any],
    operator_username: str,
    user_role: str,
    user_tenant_id: int | None,
) -> dict[str, Any]:
    idem = args.get("idempotency_key")
    if idem:
        dup = db.scalar(select(ServiceTicket).where(ServiceTicket.idempotency_key == idem))
        if dup is not None:
            return {"ok": True, "idempotent_hit": True, "ticket_no": dup.ticket_no}

    tenant: Tenant | None = None
    if user_role == "tenant_user" and user_tenant_id:
        tenant = db.scalar(select(Tenant).options(selectinload(Tenant.unit)).where(Tenant.id == user_tenant_id))
    elif args.get("unit_code"):
        u = db.scalar(select(Unit).where(Unit.unit_code == args["unit_code"].upper()))
        if u:
            tenant = db.scalar(select(Tenant).options(selectinload(Tenant.unit)).where(Tenant.unit_id == u.id))
    if tenant is None:
        tenant = db.scalar(
            select(Tenant)
            .options(selectinload(Tenant.unit))
            .where(Tenant.company_name.contains(args["company_name"]))
        )

    in_scope, verify_note = verify_service_scope(args["description"], args["title"], tenant)
    now = datetime.now(timezone.utc)
    sla = 12 if args.get("priority") == "high" else (24 if args["ticket_type"] == "repair_request" else 48)
    ticket_no = f"TK-2026-{uuid.uuid4().hex[:4].upper()}"
    ticket = ServiceTicket(
        ticket_no=ticket_no,
        ticket_type=args["ticket_type"],
        enterprise_id=tenant.id if tenant else None,
        company_name=tenant.company_name if tenant else args["company_name"],
        unit_code=(args.get("unit_code") or (tenant.unit.unit_code if tenant and tenant.unit else "")).upper(),
        category=args.get("category", "暖通空调" if "空调" in args["title"] else "综合服务"),
        title=args["title"],
        description=args["description"],
        priority=args.get("priority", "medium"),
        status="open",
        sla_hours=sla,
        due_at=now + timedelta(hours=sla),
        verified_in_scope=in_scope,
        verification_note=verify_note,
        idempotency_key=idem,
        created_by=operator_username,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return {
        "ok": True,
        "ticket_id": ticket.id,
        "ticket_no": ticket.ticket_no,
        "ticket_type": ticket.ticket_type,
        "company_name": ticket.company_name,
        "unit_code": ticket.unit_code,
        "status": ticket.status,
        "verified_in_scope": ticket.verified_in_scope,
        "verification_note": ticket.verification_note,
        "sla_hours": ticket.sla_hours,
    }


def _exec_assign_ticket(db: Session, args: dict[str, Any], operator_username: str) -> dict[str, Any]:
    ticket = db.scalar(select(ServiceTicket).where(ServiceTicket.ticket_no == args["ticket_no"]))
    if ticket is None:
        return {"ok": False, "error": f"工单 {args['ticket_no']} 不存在"}
    if "assigned" not in ALLOWED_TICKET_TRANSITIONS.get(ticket.status, set()):
        return {"ok": False, "error": f"工单当前状态为 {ticket.status}，不允许重复派单"}
    ticket.status = "assigned"
    ticket.assignee_name = args["assignee_name"]
    ticket.assignee_group = args.get("assignee_group", "暖通空调组")
    ticket.assigned_by = operator_username
    if args.get("dispatch_note"):
        ticket.verification_note = f"{ticket.verification_note} | 派单说明：{args['dispatch_note']}".strip(" |")
    db.commit()
    return {
        "ok": True,
        "ticket_no": ticket.ticket_no,
        "status": ticket.status,
        "assignee_name": ticket.assignee_name,
        "assignee_group": ticket.assignee_group,
        "assigned_by": ticket.assigned_by,
    }


def _exec_update_ticket_status(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    ticket = db.scalar(select(ServiceTicket).where(ServiceTicket.ticket_no == args["ticket_no"]))
    if ticket is None:
        return {"ok": False, "error": f"工单 {args['ticket_no']} 不存在"}
    target_status = args["new_status"]
    if target_status not in ALLOWED_TICKET_TRANSITIONS.get(ticket.status, set()):
        return {
            "ok": False,
            "error": f"状态机拒绝流转：工单当前为 {ticket.status}，禁止直接跳转至 {target_status}",
        }
    ticket.status = target_status
    if args.get("resolution_summary"):
        ticket.resolution_summary = args["resolution_summary"]
    db.commit()
    return {
        "ok": True,
        "ticket_no": ticket.ticket_no,
        "status": ticket.status,
        "resolution_summary": ticket.resolution_summary,
    }


def _exec_close_ticket(db: Session, args: dict[str, Any], operator_username: str) -> dict[str, Any]:
    ticket = db.scalar(select(ServiceTicket).where(ServiceTicket.ticket_no == args["ticket_no"]))
    if ticket is None:
        return {"ok": False, "error": f"工单 {args['ticket_no']} 不存在"}
    if "closed" not in ALLOWED_TICKET_TRANSITIONS.get(ticket.status, set()):
        return {
            "ok": False,
            "error": f"状态机拒绝关单：工单当前状态为 {ticket.status}，须先完成处置（resolved）后才可关单",
        }
    ticket.status = "closed"
    ticket.closed_by = operator_username
    ticket.resolution_summary = (
        f"{ticket.resolution_summary} | 关单归档：{args.get('closing_note', '')}".strip(" |")
    )
    db.commit()
    return {
        "ok": True,
        "ticket_no": ticket.ticket_no,
        "status": ticket.status,
        "closed_by": ticket.closed_by,
    }


# ==================== 统一入口：三道安检门 + 执行 + tool_call_logs 持久化 ====================


def invoke_tool(
    ctx: ParkToolContext,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    user_role: str = "park_admin",
    operator_username: str = "system",
    user_tenant_id: int | None = None,
    thread_id: str = "",
    enforce_hitl_block: bool = False,
) -> dict[str, Any]:
    """经过三道安检门校验后执行指定 MCP 工具，并将调用日志写入 PostgreSQL tool_call_logs。"""
    start = time.perf_counter()
    spec = TOOL_POLICIES.get(tool_name)
    agent_name = spec.agent if spec else "Unknown"
    risk_level = spec.risk_level if spec else "L0"

    with ctx.session_factory() as db:
        gate = run_three_security_gates(
            tool_name=tool_name,
            raw_arguments=arguments,
            user_role=user_role,
            user_tenant_id=user_tenant_id,
            db=db,
        )
        if not gate.passed or gate.validated_args is None or gate.spec is None:
            latency = round((time.perf_counter() - start) * 1000, 2)
            _persist_tool_log(
                ctx,
                thread_id=thread_id,
                agent_name=agent_name,
                tool_name=tool_name,
                risk_level=risk_level,
                operator_username=operator_username,
                operator_role=user_role,
                arguments=arguments,
                result_summary=gate.reason,
                status_val=gate.gate_failed or "denied",
                latency_ms=latency,
            )
            return {
                "ok": False,
                "blocked_by_gate": gate.gate_failed,
                "risk_level": risk_level,
                "error": gate.reason,
            }

        validated = gate.validated_args
        if enforce_hitl_block and gate.spec.requires_hitl:
            latency = round((time.perf_counter() - start) * 1000, 2)
            _persist_tool_log(
                ctx,
                thread_id=thread_id,
                agent_name=agent_name,
                tool_name=tool_name,
                risk_level=risk_level,
                operator_username=operator_username,
                operator_role=user_role,
                arguments=validated,
                result_summary=f"命中 {risk_level} 关键写操作，需进入 HITL 人工确认后执行",
                status_val="pending_hitl",
                latency_ms=latency,
            )
            return {
                "ok": False,
                "requires_hitl": True,
                "risk_level": risk_level,
                "validated_args": validated,
                "message": f"操作 {tool_name} 属于 {risk_level} 关键写入，已拦截并转入人工确认预览。",
            }

        try:
            if tool_name == "query_park_kpis":
                result = _exec_query_park_kpis(db, validated)
            elif tool_name == "query_occupancy_statistics":
                result = _exec_query_occupancy_statistics(db, validated)
            elif tool_name == "query_enterprise_distribution":
                result = _exec_query_enterprise_distribution(db, validated)
            elif tool_name == "query_vacant_spaces":
                result = _exec_query_vacant_spaces(db, validated)
            elif tool_name == "query_enterprise_requirements":
                result = _exec_query_enterprise_requirements(db, validated)
            elif tool_name == "match_enterprise_to_space":
                result = _exec_match_enterprise_to_space(db, validated)
            elif tool_name == "calculate_lease_plan":
                result = _exec_calculate_lease_plan(db, validated)
            elif tool_name == "create_leasing_followup_task":
                result = _exec_create_leasing_followup_task(db, validated, operator_username)
            elif tool_name == "retrieve_industry_policy":
                override = get_effective_runtime_config(ctx.settings, db)
                result = ctx.rag_service.search_policies(
                    db,
                    validated["query"],
                    user_role=user_role,
                    industry=validated.get("industry"),
                    doc_type=validated.get("doc_type"),
                    top_k=int(validated.get("top_k", 4)),
                    runtime_override=override,
                )
            elif tool_name == "query_enterprise_profile":
                result = _exec_query_enterprise_profile(db, validated, user_role, user_tenant_id)
            elif tool_name == "query_ticket_status":
                result = _exec_query_ticket_status(db, validated, user_role, user_tenant_id)
            elif tool_name == "create_service_ticket":
                result = _exec_create_service_ticket(
                    db, validated, operator_username, user_role, user_tenant_id
                )
            elif tool_name == "assign_ticket":
                result = _exec_assign_ticket(db, validated, operator_username)
            elif tool_name == "update_ticket_status":
                result = _exec_update_ticket_status(db, validated)
            elif tool_name == "close_ticket":
                result = _exec_close_ticket(db, validated, operator_username)
            else:
                raise KeyError(f"未实现的工具：{tool_name}")

            latency = round((time.perf_counter() - start) * 1000, 2)
            ctx.registry.record_call(tool_name, latency)
            summary_str = json.dumps(result, ensure_ascii=False)[:400]
            _persist_tool_log(
                ctx,
                thread_id=thread_id,
                agent_name=agent_name,
                tool_name=tool_name,
                risk_level=risk_level,
                operator_username=operator_username,
                operator_role=user_role,
                arguments=validated,
                result_summary=summary_str,
                status_val="success" if result.get("ok", True) is not False else "error",
                latency_ms=latency,
            )
            return result
        except Exception as exc:
            latency = round((time.perf_counter() - start) * 1000, 2)
            _persist_tool_log(
                ctx,
                thread_id=thread_id,
                agent_name=agent_name,
                tool_name=tool_name,
                risk_level=risk_level,
                operator_username=operator_username,
                operator_role=user_role,
                arguments=validated,
                result_summary=f"执行失败：{exc}",
                status_val="error",
                latency_ms=latency,
            )
            return {"ok": False, "error": f"工具执行失败（如实报错）：{exc}"}
