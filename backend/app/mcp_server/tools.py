"""11 个园区核心业务确定性 MCP 工具实现（供 FastMCP、LangGraph Agent 与工具中心共用）。"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings
from app.db.models import Building, PolicyDocument, Tenant, TenantAlert, Unit, WorkOrder
from app.mcp_server.registry import MCPToolRegistry
from app.services.policy_rag import PolicyRAGService

logger = logging.getLogger(__name__)


@dataclass
class ParkToolContext:
    """MCP 工具运行上下文（集中管理数据库会话、政策 RAG、Redis 锁与调用指标）。"""

    settings: Settings
    session_factory: sessionmaker[Session]
    rag_service: PolicyRAGService
    registry: MCPToolRegistry
    redis_client: redis.Redis | None = None

    @contextmanager
    def distributed_lock(self, key: str, ttl_seconds: int = 15) -> Iterator[bool]:
        """优先使用 Redis SET NX EX 获取分布式锁；Redis 不可达时优雅退化为进程内放行。"""
        if self.redis_client is None:
            yield True
            return
        token = uuid.uuid4().hex
        acquired = False
        try:
            acquired = bool(self.redis_client.set(key, token, nx=True, ex=ttl_seconds))
        except Exception as exc:
            logger.debug("Redis 分布锁不可达，降级放行 %s: %s", key, exc)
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


def _timed(ctx: ParkToolContext, tool_name: str, fn: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        return fn(*args, **kwargs)
    finally:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        ctx.registry.record_call(tool_name, latency_ms)


# ==================== 一、空间房源工具（3 个） ====================


def tool_search_units(
    ctx: ParkToolContext,
    required_area_sqm: float,
    industry: str,
    budget_per_sqm: float | None = None,
    min_floor_height_m: float = 3.5,
    min_load_kn: float = 3.0,
) -> dict[str, Any]:
    """按面积、层高、承重、业态准入与预算筛选可租房源并多维评分。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            units = db.scalars(
                select(Unit)
                .options(selectinload(Unit.building))
                .where(Unit.status == "available")
                .order_by(Unit.unit_code.asc())
            ).all()

            candidates: list[dict[str, Any]] = []
            for unit in units:
                b: Building = unit.building
                reasons: list[str] = []
                # 硬约束：层高与承重
                if unit.floor_height_m < min_floor_height_m:
                    continue
                if unit.load_kn < min_load_kn:
                    continue

                # 面积评分（允许 0.7x ~ 2.2x 弹性）
                ratio = unit.area_sqm / max(required_area_sqm, 1.0)
                if ratio < 0.65 or ratio > 2.4:
                    continue
                area_score = max(10.0, 40.0 - abs(ratio - 1.05) * 28.0)

                # 业态准入评分
                allowed = b.allowed_industries or []
                industry_fit = any(
                    industry in item or item in industry for item in allowed
                )
                if industry_fit:
                    industry_score = 35.0
                    reasons.append(f"符合{b.name}业态准入")
                else:
                    industry_score = 8.0
                    reasons.append("需额外确认跨业态准入")

                # 预算适配评分
                budget_score = 25.0
                if budget_per_sqm is not None:
                    if budget_per_sqm >= unit.list_rent_per_sqm:
                        budget_score = 25.0
                        reasons.append("预算覆盖挂牌价")
                    elif budget_per_sqm >= unit.floor_rent_per_sqm:
                        budget_score = 20.0
                        reasons.append("预算处于可谈判区间（高于底价）")
                    else:
                        budget_score = 12.0
                        reasons.append(
                            f"目标预算低于底价 {unit.floor_rent_per_sqm} 元/㎡·月，需审批主管特批"
                        )

                total_score = round(min(100.0, area_score + industry_score + budget_score), 1)
                candidates.append(
                    {
                        "unit_id": unit.id,
                        "unit_code": unit.unit_code,
                        "building_code": b.code,
                        "building_name": b.name,
                        "building_type": b.building_type,
                        "floor": unit.floor,
                        "area_sqm": unit.area_sqm,
                        "floor_height_m": unit.floor_height_m,
                        "load_kn": unit.load_kn,
                        "list_rent_per_sqm": unit.list_rent_per_sqm,
                        "floor_rent_per_sqm": unit.floor_rent_per_sqm,
                        "property_fee_per_sqm": b.property_fee_per_sqm,
                        "industry_fit": industry_fit,
                        "match_score": total_score,
                        "reasons": reasons,
                        "tags": unit.tags or [],
                    }
                )

            candidates.sort(key=lambda item: (item["industry_fit"], item["match_score"]), reverse=True)
            return {"count": len(candidates), "candidates": candidates[:5]}

    return _timed(ctx, "search_units", _run)


def tool_get_unit_detail(ctx: ParkToolContext, unit_id: int) -> dict[str, Any]:
    """查询单个房源与所属楼宇完整信息。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            unit = db.scalar(
                select(Unit).options(selectinload(Unit.building)).where(Unit.id == unit_id)
            )
            if unit is None:
                return {"found": False, "error": f"未找到房源 ID={unit_id}"}
            b = unit.building
            return {
                "found": True,
                "unit_id": unit.id,
                "unit_code": unit.unit_code,
                "floor": unit.floor,
                "area_sqm": unit.area_sqm,
                "floor_height_m": unit.floor_height_m,
                "load_kn": unit.load_kn,
                "list_rent_per_sqm": unit.list_rent_per_sqm,
                "floor_rent_per_sqm": unit.floor_rent_per_sqm,
                "status": unit.status,
                "locked_by_lead_id": unit.locked_by_lead_id,
                "tags": unit.tags or [],
                "building": {
                    "code": b.code,
                    "name": b.name,
                    "building_type": b.building_type,
                    "allowed_industries": b.allowed_industries or [],
                    "property_fee_per_sqm": b.property_fee_per_sqm,
                    "base_rent_floor": b.base_rent_floor,
                    "address": b.address,
                    "amenities": b.amenities or [],
                },
            }

    return _timed(ctx, "get_unit_detail", _run)


def tool_update_unit_lock(
    ctx: ParkToolContext,
    unit_id: int,
    action: str = "lock",
    lead_id: int | None = None,
) -> dict[str, Any]:
    """锁定、释放或标记房源为已租，防止并发撞房。"""

    def _run() -> dict[str, Any]:
        with ctx.distributed_lock(f"park:lock:unit:{unit_id}", ttl_seconds=10) as acquired:
            if not acquired:
                return {"ok": False, "error": "房源正在被其他业务操作锁定，请稍后重试"}
            with ctx.session_factory() as db:
                unit = db.get(Unit, unit_id)
                if unit is None:
                    return {"ok": False, "error": f"房源 ID={unit_id} 不存在"}
                if action == "lock":
                    if unit.status == "leased":
                        return {"ok": False, "error": f"房源 {unit.unit_code} 已处于签约出租状态"}
                    unit.status = "reserved"
                    unit.locked_by_lead_id = lead_id
                elif action == "release":
                    unit.status = "available"
                    unit.locked_by_lead_id = None
                elif action == "lease":
                    unit.status = "leased"
                    unit.locked_by_lead_id = lead_id
                else:
                    return {"ok": False, "error": f"不支持的操作类型: {action}"}
                db.commit()
                return {
                    "ok": True,
                    "unit_id": unit.id,
                    "unit_code": unit.unit_code,
                    "status": unit.status,
                    "locked_by_lead_id": unit.locked_by_lead_id,
                }

    return _timed(ctx, "update_unit_lock", _run)


# ==================== 二、政策 RAG 工具（2 个） ====================


def tool_search_policies(
    ctx: ParkToolContext,
    query: str,
    industry: str | None = None,
    qualifications: list[str] | None = None,
    building_type: str | None = None,
    top_k: int = 4,
) -> dict[str, Any]:
    """混合检索园区产业政策并返回带原文条款引用的结果。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            hits = ctx.rag_service.search_policies(
                db,
                query,
                industry=industry,
                qualifications=qualifications,
                building_type=building_type,
                top_k=top_k,
            )
            return {"count": len(hits), "policies": hits}

    return _timed(ctx, "search_policies", _run)


def tool_estimate_policy_subsidy(
    ctx: ParkToolContext,
    policy_codes: list[str],
    area_sqm: float,
    rent_per_sqm: float,
    qualifications: list[str] | None = None,
    headcount: int = 40,
) -> dict[str, Any]:
    """按匹配政策条款确定性估算年度可享补贴金额。"""

    def _run() -> dict[str, Any]:
        quals = set(qualifications or [])
        annual_rent_wan = (area_sqm * rent_per_sqm * 12.0) / 10_000.0
        breakdown: list[dict[str, Any]] = []
        total_wan = 0.0

        with ctx.session_factory() as db:
            policies = db.scalars(
                select(PolicyDocument).where(PolicyDocument.policy_code.in_(policy_codes))
            ).all()
            for policy in policies:
                est = 0.0
                formula = ""
                if policy.category == "租金补贴":
                    rate = policy.subsidy_rate or 0.25
                    est = min(policy.max_subsidy_amount, annual_rent_wan * rate)
                    formula = f"年租金 {annual_rent_wan:.2f} 万元 × {int(rate * 100)}%，封顶 {policy.max_subsidy_amount:.0f} 万元"
                elif policy.category == "研发资助":
                    base = 20.0 if "高新技术企业" in quals else 10.0
                    bonus = 30.0 if "专精特新" in quals else 0.0
                    est = min(policy.max_subsidy_amount, base + bonus)
                    formula = f"高新/专精特新分档叠加测算，封顶 {policy.max_subsidy_amount:.0f} 万元"
                elif policy.category == "人才奖励":
                    eligible_people = max(5, int(headcount * 0.35))
                    est = min(policy.max_subsidy_amount, eligible_people * 0.5)
                    formula = f"按 {eligible_people} 名核心研发人才 × 0.5 万元/年估算"
                elif policy.category == "税收返还":
                    est = min(policy.max_subsidy_amount, max(18.0, area_sqm * 0.035))
                    formula = f"结合总部面积 {area_sqm:.0f}㎡ 地方留存贡献预估，封顶 {policy.max_subsidy_amount:.0f} 万元"
                else:
                    rate = policy.subsidy_rate or 0.15
                    est = min(policy.max_subsidy_amount, annual_rent_wan * rate)
                    formula = f"按年度租金 {int(rate * 100)}% 扶持标准测算"

                est = round(est, 2)
                total_wan += est
                breakdown.append(
                    {
                        "policy_code": policy.policy_code,
                        "title": policy.title,
                        "category": policy.category,
                        "estimated_subsidy_wan": est,
                        "max_subsidy_amount": policy.max_subsidy_amount,
                        "formula": formula,
                    }
                )

        return {
            "annual_rent_wan": round(annual_rent_wan, 2),
            "total_estimated_subsidy_wan": round(total_wan, 2),
            "breakdown": breakdown,
        }

    return _timed(ctx, "estimate_policy_subsidy", _run)


# ==================== 三、测算与合规工具（2 个） ====================


def tool_calculate_lease_quote(
    ctx: ParkToolContext,
    unit_id: int,
    proposed_rent_per_sqm: float | None = None,
    free_months: int = 1,
    lease_months: int = 36,
    estimated_annual_subsidy_wan: float = 0.0,
) -> dict[str, Any]:
    """确定性测算租金、物业费、免租期、押金与扣补贴后首年净入驻成本。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            unit = db.scalar(
                select(Unit).options(selectinload(Unit.building)).where(Unit.id == unit_id)
            )
            if unit is None:
                return {"ok": False, "error": f"房源 ID={unit_id} 不存在"}
            b = unit.building
            quoted_rent = (
                round(float(proposed_rent_per_sqm), 2)
                if proposed_rent_per_sqm is not None
                else round(max(unit.floor_rent_per_sqm, unit.list_rent_per_sqm * 0.95), 2)
            )
            monthly_rent = round(unit.area_sqm * quoted_rent, 2)
            monthly_property_fee = round(unit.area_sqm * b.property_fee_per_sqm, 2)
            monthly_total = round(monthly_rent + monthly_property_fee, 2)
            billable_first_year_months = max(0, 12 - free_months)
            first_year_rent = round(monthly_rent * billable_first_year_months, 2)
            first_year_property_fee = round(monthly_property_fee * 12, 2)
            first_year_gross = round(first_year_rent + first_year_property_fee, 2)
            subsidy_yuan = round(estimated_annual_subsidy_wan * 10_000.0, 2)
            first_year_net = round(max(0.0, first_year_gross - subsidy_yuan), 2)
            effective_rent_per_sqm = round(first_year_net / (unit.area_sqm * 12.0), 2)
            deposit_yuan = round(monthly_total * 2.0, 2)
            discount_rate = round((1.0 - quoted_rent / unit.list_rent_per_sqm) * 100.0, 2)

            standard_plan = {
                "name": "标准挂牌方案",
                "rent_per_sqm": unit.list_rent_per_sqm,
                "free_months": 1,
                "monthly_rent": round(unit.area_sqm * unit.list_rent_per_sqm, 2),
                "first_year_total_wan": round(
                    (unit.area_sqm * unit.list_rent_per_sqm * 11 + first_year_property_fee) / 10_000.0,
                    2,
                ),
            }
            preferential_plan = {
                "name": "定制优惠方案",
                "rent_per_sqm": quoted_rent,
                "free_months": free_months,
                "monthly_rent": monthly_rent,
                "first_year_gross_wan": round(first_year_gross / 10_000.0, 2),
                "first_year_net_wan": round(first_year_net / 10_000.0, 2),
            }

            return {
                "ok": True,
                "unit_id": unit.id,
                "unit_code": unit.unit_code,
                "building_name": b.name,
                "area_sqm": unit.area_sqm,
                "list_rent_per_sqm": unit.list_rent_per_sqm,
                "floor_rent_per_sqm": unit.floor_rent_per_sqm,
                "proposed_rent_per_sqm": quoted_rent,
                "discount_pct": discount_rate,
                "free_months": free_months,
                "lease_months": lease_months,
                "monthly_rent_yuan": monthly_rent,
                "monthly_property_fee_yuan": monthly_property_fee,
                "deposit_yuan": deposit_yuan,
                "first_year_gross_wan": round(first_year_gross / 10_000.0, 2),
                "estimated_annual_subsidy_wan": round(estimated_annual_subsidy_wan, 2),
                "first_year_net_wan": round(first_year_net / 10_000.0, 2),
                "effective_net_cost_per_sqm": effective_rent_per_sqm,
                "standard_plan": standard_plan,
                "preferential_plan": preferential_plan,
            }

    return _timed(ctx, "calculate_lease_quote", _run)


def tool_check_compliance_rules(
    ctx: ParkToolContext,
    unit_id: int,
    industry: str,
    proposed_rent_per_sqm: float,
    free_months: int = 1,
    policy_codes: list[str] | None = None,
) -> dict[str, Any]:
    """独立交叉核验业态准入、政策适用楼宇一致性、底价红线与折扣审批等级。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            unit = db.scalar(
                select(Unit).options(selectinload(Unit.building)).where(Unit.id == unit_id)
            )
            if unit is None:
                return {"passed": False, "requires_director_approval": True, "issues": ["房源不存在"]}
            b = unit.building
            issues: list[str] = []
            warnings: list[str] = []
            incompatible_policies: list[str] = []
            requires_director = False

            # 1. 业态准入检查
            allowed = b.allowed_industries or []
            if not any(industry in item or item in industry for item in allowed):
                warnings.append(f"行业「{industry}」不在{b.name}优先准入目录（{', '.join(allowed)}）内，需主管复核")
                requires_director = True

            # 2. 房源底价红线检查
            if proposed_rent_per_sqm < unit.floor_rent_per_sqm:
                gap = round(unit.floor_rent_per_sqm - proposed_rent_per_sqm, 2)
                issues.append(
                    f"报价 {proposed_rent_per_sqm:.2f} 元/㎡·月 低于房源底价 {unit.floor_rent_per_sqm:.2f} 元/㎡·月"
                    f"（差额 {gap:.2f} 元/㎡·月），触发超底价红线，必须由审批主管特批"
                )
                requires_director = True

            # 3. 折扣率与免租期红线检查
            discount_pct = (1.0 - proposed_rent_per_sqm / unit.list_rent_per_sqm) * 100.0
            if discount_pct > 15.0:
                warnings.append(f"综合让利幅度达 {discount_pct:.1f}%（超过 15% 授权线），需审批主管特批")
                requires_director = True
            if free_months > 2:
                issues.append(f"免租期 {free_months} 个月超出招商专员 2 个月权限，需审批主管特批")
                requires_director = True

            # 4. 政策适用楼宇类型一致性检查
            if policy_codes:
                policies = db.scalars(
                    select(PolicyDocument).where(PolicyDocument.policy_code.in_(policy_codes))
                ).all()
                for policy in policies:
                    valid_types = policy.applicable_building_types or []
                    if valid_types and b.building_type not in valid_types:
                        incompatible_policies.append(policy.policy_code)
                        issues.append(
                            f"政策 {policy.policy_code}《{policy.title}》仅适用 {'/'.join(valid_types)}，"
                            f"与所选楼宇类型「{b.building_type}」不匹配"
                        )

            passed = len(issues) == 0 and not requires_director
            approval_level = "approval_director" if requires_director else "leasing_manager"
            return {
                "passed": passed,
                "requires_director_approval": requires_director,
                "approval_level": approval_level,
                "floor_rent_per_sqm": unit.floor_rent_per_sqm,
                "proposed_rent_per_sqm": proposed_rent_per_sqm,
                "discount_pct": round(discount_pct, 2),
                "issues": issues,
                "warnings": warnings,
                "incompatible_policies": incompatible_policies,
            }

    return _timed(ctx, "check_compliance_rules", _run)


# ==================== 四、租户与工单工具（4 个） ====================


def tool_create_onboarding_workorders(
    ctx: ParkToolContext,
    company_name: str,
    unit_code: str,
    lead_id: int | None = None,
    tenant_id: int | None = None,
) -> dict[str, Any]:
    """按签约入驻方案批量拆建 4 张跨部门入驻交付工单并写入依赖与 SLA。"""

    def _run() -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        suffix = uuid.uuid4().hex[:6].upper()
        specs = [
            (
                f"WO-ONB-{suffix}-01",
                "法务签约",
                "法务财务部",
                f"{company_name}（{unit_code}）正式租赁合同用印与押金收款核对",
                "完成正式租赁合同、补充协议用印归档及首期租金/押金到账核验。",
                "high",
                24,
                None,
                "林财务（法务财务部）",
                "按园区签约交付 SOP：核验主体证照、合同审批流编号与押金回单。",
            ),
            (
                f"WO-ONB-{suffix}-02",
                "物业验房",
                "物业工程部",
                f"{company_name}（{unit_code}）现场验房交接与装修审批备案",
                "核对水电表底数、消防验收状态、承重/配电条件并移交房源钥匙。",
                "high",
                48,
                f"WO-ONB-{suffix}-01",
                "赵工（物业工程部）",
                "完成《房源交接确认单》签署，若涉及二次装修同步开通物业施工许可。",
            ),
            (
                f"WO-ONB-{suffix}-03",
                "IT网络门禁",
                "信息化部",
                f"{company_name}（{unit_code}）光纤宽带开通与梯控门禁批量授权",
                "配置办公/车间千兆光纤接入、企业访客系统账号及员工人脸门禁下发。",
                "medium",
                48,
                f"WO-ONB-{suffix}-02",
                "刘工（信息化部）",
                "同步企业人员花名册至智慧门禁平台并完成弱电井跳线测试。",
            ),
            (
                f"WO-ONB-{suffix}-04",
                "工商企服",
                "企业服务部",
                f"{company_name}（{unit_code}）工商注册地址变更与首批政策申报建档",
                "提供园区注册地址证明材料，并建立高新/租金补贴政策申报提醒日历。",
                "medium",
                72,
                f"WO-ONB-{suffix}-01",
                "周清雅",
                "开具星河智谷场地使用证明并安排企服专员完成首次入驻回访。",
            ),
        ]

        created: list[dict[str, Any]] = []
        with ctx.session_factory() as db:
            for (
                order_no,
                category,
                department,
                title,
                description,
                priority,
                sla_hours,
                depends_on,
                assignee,
                sop,
            ) in specs:
                order = WorkOrder(
                    order_no=order_no,
                    order_type="onboarding",
                    category=category,
                    department=department,
                    title=title,
                    description=description,
                    priority=priority,
                    status="todo",
                    sla_hours=sla_hours,
                    due_at=now + timedelta(hours=sla_hours),
                    depends_on_order_no=depends_on,
                    lead_id=lead_id,
                    tenant_id=tenant_id,
                    assignee_name=assignee,
                    sop_summary=sop,
                )
                db.add(order)
                db.flush()
                created.append(
                    {
                        "id": order.id,
                        "order_no": order.order_no,
                        "category": order.category,
                        "department": order.department,
                        "title": order.title,
                        "priority": order.priority,
                        "status": order.status,
                        "sla_hours": order.sla_hours,
                        "depends_on_order_no": order.depends_on_order_no,
                        "assignee_name": order.assignee_name,
                    }
                )
            db.commit()
        return {"created_count": len(created), "workorders": created}

    return _timed(ctx, "create_onboarding_workorders", _run)


def tool_scan_tenant_alerts(
    ctx: ParkToolContext,
    expiring_days_threshold: int = 90,
) -> dict[str, Any]:
    """带 Redis 分布锁扫描在园企业合同临期、扩租信号与可申报新政策机会。"""

    def _run() -> dict[str, Any]:
        with ctx.distributed_lock("park:lock:tenant_scan", ttl_seconds=20) as acquired:
            if not acquired:
                return {"skipped": True, "reason": "巡检任务正在执行中", "alerts": []}

            today = date.today()
            created_alerts: list[dict[str, Any]] = []

            with ctx.session_factory() as db:
                tenants = db.scalars(
                    select(Tenant)
                    .options(selectinload(Tenant.unit).selectinload(Unit.building))
                    .where(Tenant.status != "exited")
                ).all()

                def _upsert_alert(
                    tenant: Tenant,
                    alert_type: str,
                    severity: str,
                    title: str,
                    summary: str,
                    recommended_action: str,
                ) -> None:
                    existing = db.scalar(
                        select(TenantAlert).where(
                            TenantAlert.tenant_id == tenant.id,
                            TenantAlert.alert_type == alert_type,
                            TenantAlert.status.in_(["open", "in_review"]),
                        )
                    )
                    if existing is None:
                        alert = TenantAlert(
                            tenant_id=tenant.id,
                            alert_type=alert_type,
                            severity=severity,
                            title=title,
                            summary=summary,
                            recommended_action=recommended_action,
                            status="open",
                        )
                        db.add(alert)
                        db.flush()
                        created_alerts.append(
                            {
                                "id": alert.id,
                                "tenant_id": tenant.id,
                                "company_name": tenant.company_name,
                                "alert_type": alert.alert_type,
                                "severity": alert.severity,
                                "title": alert.title,
                            }
                        )

                for tenant in tenants:
                    days_left = (tenant.lease_end_date - today).days
                    unit = tenant.unit
                    building = unit.building

                    # 1. 合同临期预警（<= 90 天）
                    if days_left <= expiring_days_threshold:
                        severity = "high" if days_left <= 45 else "medium"
                        _upsert_alert(
                            tenant=tenant,
                            alert_type="lease_expiring",
                            severity=severity,
                            title=f"{tenant.company_name} 租赁合同将于 {days_left} 天后到期",
                            summary=(
                                f"企业承租 {unit.unit_code}（{unit.area_sqm:.0f}㎡，{building.name}），"
                                f"合同到期日为 {tenant.lease_end_date}，当前月租 {tenant.monthly_rent:,.0f} 元。"
                            ),
                            recommended_action="建议立即发起续约挽留方案测算，匹配《XH-POL-2026-06 扩租与续约稳企扶持办法》并提请审批主管审核优惠。",
                        )

                    # 2. 扩租信号预警
                    if tenant.expansion_signal:
                        _upsert_alert(
                            tenant=tenant,
                            alert_type="expansion_signal",
                            severity="high",
                            title=f"{tenant.company_name} 存在明确扩租需求信号",
                            summary=tenant.expansion_note or f"企业在 {building.name} 产线/团队扩张，需评估相邻可租房源。",
                            recommended_action="建议联动空间房源工具筛选同楼栋大面积房源，并叠加首年 15% 扩租面积租金减免政策。",
                        )

                    # 3. 高新/专精特新政策申报机会预警
                    quals = tenant.qualifications or []
                    if ("专精特新" in quals or "高新技术企业" in quals) and days_left > 120:
                        matched = ctx.rag_service.search_policies(
                            db,
                            f"{tenant.industry} {' '.join(quals)} 研发 人才 资助",
                            industry=tenant.industry,
                            qualifications=quals,
                            building_type=building.building_type,
                            top_k=2,
                        )
                        if matched:
                            top_p = matched[0]
                            _upsert_alert(
                                tenant=tenant,
                                alert_type="policy_opportunity",
                                severity="low",
                                title=f"{tenant.company_name} 符合《{top_p['title']}》申报条件",
                                summary=(
                                    f"结合企业资质（{'、'.join(quals)}）与行业（{tenant.industry}），"
                                    f"匹配政策 {top_p['policy_code']}，单家年度最高补贴 {top_p['max_subsidy_amount']:.0f} 万元。"
                                ),
                                recommended_action="建议企服专员主动对接企业财务与人事团队，在集中受理窗口前完成申报辅导。",
                            )

                db.commit()
                open_total = db.scalars(
                    select(TenantAlert).where(TenantAlert.status.in_(["open", "in_review"]))
                ).all()

            return {
                "skipped": False,
                "scanned_tenants": len(tenants),
                "newly_created_count": len(created_alerts),
                "total_open_alerts": len(open_total),
                "newly_created": created_alerts,
            }

    return _timed(ctx, "scan_tenant_alerts", _run)


def tool_dispatch_service_ticket(
    ctx: ParkToolContext,
    tenant_id: int,
    title: str,
    description: str,
) -> dict[str, Any]:
    """对日常企服诉求执行智能分类、SOP/政策匹配、SLA 设定与派单。"""

    def _run() -> dict[str, Any]:
        combined = f"{title} {description}"
        if any(k in combined for k in ("配电", "增容", "空调", "漏水", "电梯", "维修", "报修", "消防", "装修")):
            category = "设备报修"
            department = "物业工程部"
            priority = "high" if any(k in combined for k in ("漏水", "停电", "消防", "故障", "增容")) else "medium"
            sla_hours = 12 if priority == "high" else 24
            assignee = "赵工（物业工程部）"
            sop = "依据物业工程响应 SOP：高优设备/配电诉求 2 小时内现场勘查，12-24 小时内形成处置方案并反馈租户。"
        elif any(k in combined for k in ("网络", "宽带", "光纤", "门禁", "车牌", "停车", "Wi-Fi", "梯控")):
            category = "IT网络门禁"
            department = "信息化部"
            priority = "medium"
            sla_hours = 24
            assignee = "刘工（信息化部）"
            sop = "依据智慧园区弱电与门禁 SOP：核验企业授权人信息后于 24 小时内完成门禁/网络策略下发。"
        elif any(k in combined for k in ("政策", "补贴", "高新", "专精特新", "人才", "申报", "税收", "工商")):
            category = "政策申报"
            department = "企业服务部"
            priority = "medium"
            sla_hours = 48
            assignee = "周清雅"
            sop = "依据企服政策辅导 SOP：优先检索最新产业政策原文并核对企业资质与纳税条件，48 小时内提供申报材料清单。"
        elif any(k in combined for k in ("扩租", "续租", "换房", "退租", "合同", "发票", "账单")):
            category = "空间变更"
            department = "法务财务部" if any(k in combined for k in ("发票", "账单", "合同")) else "企业服务部"
            priority = "high" if any(k in combined for k in ("扩租", "续租")) else "medium"
            sla_hours = 24
            assignee = "陈明远" if any(k in combined for k in ("扩租", "续租")) else "林财务（法务财务部）"
            sop = "依据存量客户空间变更与续约 SOP：联动招商部核查相邻可租房源与续约稳企优惠，24 小时内回访对接。"
        else:
            category = "综合咨询"
            department = "企业服务部"
            priority = "low"
            sla_hours = 48
            assignee = "周清雅"
            sop = "依据企业服务首问负责制：企服专员 48 小时内闭环回复并在工单系统归档。"

        with ctx.session_factory() as db:
            tenant = db.scalar(
                select(Tenant)
                .options(selectinload(Tenant.unit).selectinload(Unit.building))
                .where(Tenant.id == tenant_id)
            )
            if tenant is None:
                return {"ok": False, "error": f"在园租户 ID={tenant_id} 不存在"}

            # 政策类诉求自动附带 Milvus 政策原文检索指引
            if category == "政策申报":
                hits = ctx.rag_service.search_policies(
                    db,
                    combined,
                    industry=tenant.industry,
                    qualifications=tenant.qualifications or [],
                    building_type=tenant.unit.building.building_type,
                    top_k=1,
                )
                if hits:
                    sop = (
                        f"{sop} 已自动命中关联政策 {hits[0]['policy_code']}《{hits[0]['title']}》"
                        f"（单家上限 {hits[0]['max_subsidy_amount']:.0f} 万元）。"
                    )

            now = datetime.now(timezone.utc)
            order = WorkOrder(
                order_no=f"WO-SRV-{uuid.uuid4().hex[:6].upper()}",
                order_type="service",
                category=category,
                department=department,
                title=title,
                description=description,
                priority=priority,
                status="todo",
                sla_hours=sla_hours,
                due_at=now + timedelta(hours=sla_hours),
                tenant_id=tenant.id,
                assignee_name=assignee,
                sop_summary=sop,
            )
            db.add(order)
            db.commit()
            db.refresh(order)

            return {
                "ok": True,
                "workorder": {
                    "id": order.id,
                    "order_no": order.order_no,
                    "order_type": order.order_type,
                    "category": order.category,
                    "department": order.department,
                    "title": order.title,
                    "priority": order.priority,
                    "status": order.status,
                    "sla_hours": order.sla_hours,
                    "due_at": order.due_at.isoformat(),
                    "tenant_id": order.tenant_id,
                    "company_name": tenant.company_name,
                    "assignee_name": order.assignee_name,
                    "sop_summary": order.sop_summary,
                },
            }

    return _timed(ctx, "dispatch_service_ticket", _run)


def tool_get_tenant_profile(ctx: ParkToolContext, tenant_id: int) -> dict[str, Any]:
    """查询在园租户完整档案、剩余租期、关联房源、预警与工单。"""

    def _run() -> dict[str, Any]:
        with ctx.session_factory() as db:
            tenant = db.scalar(
                select(Tenant)
                .options(selectinload(Tenant.unit).selectinload(Unit.building))
                .where(Tenant.id == tenant_id)
            )
            if tenant is None:
                return {"found": False, "error": f"租户 ID={tenant_id} 不存在"}
            unit = tenant.unit
            building = unit.building
            alerts = db.scalars(
                select(TenantAlert).where(TenantAlert.tenant_id == tenant.id).order_by(TenantAlert.id.desc())
            ).all()
            orders = db.scalars(
                select(WorkOrder).where(WorkOrder.tenant_id == tenant.id).order_by(WorkOrder.id.desc())
            ).all()
            return {
                "found": True,
                "tenant_id": tenant.id,
                "company_name": tenant.company_name,
                "industry": tenant.industry,
                "qualifications": tenant.qualifications or [],
                "contact_name": tenant.contact_name,
                "contact_phone": tenant.contact_phone,
                "headcount": tenant.headcount,
                "annual_revenue_wan": tenant.annual_revenue_wan,
                "unit_id": unit.id,
                "unit_code": unit.unit_code,
                "building_name": building.name,
                "building_type": building.building_type,
                "area_sqm": unit.area_sqm,
                "lease_start_date": str(tenant.lease_start_date),
                "lease_end_date": str(tenant.lease_end_date),
                "days_until_expiry": (tenant.lease_end_date - date.today()).days,
                "monthly_rent": tenant.monthly_rent,
                "property_fee_monthly": tenant.property_fee_monthly,
                "expansion_signal": tenant.expansion_signal,
                "expansion_note": tenant.expansion_note,
                "status": tenant.status,
                "alerts": [
                    {
                        "id": a.id,
                        "alert_type": a.alert_type,
                        "severity": a.severity,
                        "title": a.title,
                        "status": a.status,
                    }
                    for a in alerts
                ],
                "workorders": [
                    {
                        "id": o.id,
                        "order_no": o.order_no,
                        "category": o.category,
                        "title": o.title,
                        "status": o.status,
                    }
                    for o in orders
                ],
            }

    return _timed(ctx, "get_tenant_profile", _run)


def invoke_tool(ctx: ParkToolContext, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """按名称统一调度 11 个标准 MCP 工具。"""
    dispatch_map: dict[str, Any] = {
        "search_units": tool_search_units,
        "get_unit_detail": tool_get_unit_detail,
        "update_unit_lock": tool_update_unit_lock,
        "search_policies": tool_search_policies,
        "estimate_policy_subsidy": tool_estimate_policy_subsidy,
        "calculate_lease_quote": tool_calculate_lease_quote,
        "check_compliance_rules": tool_check_compliance_rules,
        "create_onboarding_workorders": tool_create_onboarding_workorders,
        "scan_tenant_alerts": tool_scan_tenant_alerts,
        "dispatch_service_ticket": tool_dispatch_service_ticket,
        "get_tenant_profile": tool_get_tenant_profile,
    }
    handler = dispatch_map.get(tool_name)
    if handler is None:
        raise KeyError(f"未注册的 MCP 工具：{tool_name}")
    return handler(ctx, **arguments)
