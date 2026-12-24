"""园区智营罗盘（ParkOps Agent）基础业务台账、经营统计、工单与日志查询路由（带 RBAC 硬隔离）。"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.security import get_current_user, get_optional_user, require_roles
from app.db.models import (
    AuditLog,
    Building,
    ChatSession,
    Lead,
    LeasingFollowupTask,
    PolicyDocument,
    ServiceTicket,
    SystemSetting,
    Tenant,
    ToolCallLog,
    Unit,
    User,
)
from app.db.session import get_db

router = APIRouter(prefix="/api/v1", tags=["园区经营与业务台账"])


class RuntimeSettingsOut(BaseModel):
    config_source: str = ".env"
    llm_mode: Literal["external", "local"]
    llm_engine_label: str
    llm_base_url: str
    llm_api_key_masked: str
    llm_has_api_key: bool
    llm_model: str
    llm_timeout_seconds: float
    llm_temperature: float
    embedding_mode: Literal["external", "local"]
    embedding_base_url: str
    embedding_api_key_masked: str
    embedding_has_api_key: bool
    embedding_model: str
    embedding_dim: int
    reranker_mode: Literal["external", "local"]
    reranker_base_url: str
    reranker_api_key_masked: str
    reranker_has_api_key: bool
    reranker_model: str
    rag_confidence_threshold: float


class ModelConnectivityItem(BaseModel):
    service: Literal["llm", "embedding", "reranker"]
    label: str
    mode: Literal["external", "local"]
    status: Literal["connected", "fallback_local", "error"]
    model: str
    base_url: str
    latency_ms: float | None = None
    detail: str


class ModelConnectivityResponse(BaseModel):
    config_source: str = ".env"
    overall_status: Literal["connected", "local_only", "degraded"]
    results: list[ModelConnectivityItem]


class LeadCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    industry: str = Field(min_length=1, max_length=64)
    contact_name: str = Field(min_length=1, max_length=64)
    contact_phone: str = Field(min_length=4, max_length=32)
    required_area_sqm: float = Field(gt=0)
    budget_per_sqm: float = Field(gt=0)
    min_floor_height_m: float = Field(default=3.5, gt=0)
    min_load_kn: float = Field(default=3.0, gt=0)
    desired_lease_months: int = Field(default=36, ge=12, le=120)
    qualifications: list[str] = Field(default_factory=list)
    headcount: int = Field(default=40, ge=1)
    expected_move_in_date: date
    special_requirements: str = ""


class UnitCreate(BaseModel):
    building_id: int
    unit_code: str = Field(min_length=2, max_length=32)
    floor: int = Field(ge=1)
    area_sqm: float = Field(gt=0)
    floor_height_m: float = Field(gt=0)
    load_kn: float = Field(gt=0)
    list_rent_per_sqm: float = Field(gt=0)
    floor_rent_per_sqm: float = Field(gt=0)
    vacant_days: int = Field(default=0, ge=0)
    tags: list[str] = Field(default_factory=list)


def _mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}****{secret[-4:]}"


def get_effective_runtime_config(settings: Settings, db: Session | None = None) -> dict[str, str]:
    """统一以项目根目录 .env (Settings) 为唯一模型配置源，避免数据库覆盖导致配置冲突。"""
    _ = db
    return {
        "llm_base_url": settings.llm_base_url.strip(),
        "llm_api_key": settings.llm_api_key.strip(),
        "llm_model": settings.llm_model.strip() or "deepseek-chat",
        "embedding_base_url": settings.embedding_base_url.strip(),
        "embedding_api_key": settings.embedding_api_key.strip(),
        "embedding_model": settings.embedding_model.strip() or "BAAI/bge-m3",
        "reranker_base_url": settings.reranker_base_url.strip(),
        "reranker_api_key": settings.reranker_api_key.strip(),
        "reranker_model": settings.reranker_model.strip() or "BAAI/bge-reranker-large",
    }


def _build_settings_out(settings: Settings, db: Session | None = None) -> RuntimeSettingsOut:
    effective = get_effective_runtime_config(settings, db)
    llm_mode: Literal["external", "local"] = (
        "external" if (effective["llm_api_key"] and effective["llm_base_url"]) else "local"
    )
    embedding_mode: Literal["external", "local"] = (
        "external"
        if (effective["embedding_api_key"] and effective["embedding_base_url"])
        else "local"
    )
    reranker_mode: Literal["external", "local"] = (
        "external"
        if (effective["reranker_api_key"] and effective["reranker_base_url"])
        else "local"
    )
    return RuntimeSettingsOut(
        config_source=".env",
        llm_mode=llm_mode,
        llm_engine_label="外部大模型 API" if llm_mode == "external" else "内置本地引擎",
        llm_base_url=effective["llm_base_url"],
        llm_api_key_masked=_mask_secret(effective["llm_api_key"]),
        llm_has_api_key=bool(effective["llm_api_key"]),
        llm_model=effective["llm_model"],
        llm_timeout_seconds=float(settings.llm_timeout_seconds),
        llm_temperature=float(settings.llm_temperature),
        embedding_mode=embedding_mode,
        embedding_base_url=effective["embedding_base_url"],
        embedding_api_key_masked=_mask_secret(effective["embedding_api_key"]),
        embedding_has_api_key=bool(effective["embedding_api_key"]),
        embedding_model=effective["embedding_model"],
        embedding_dim=settings.embedding_dim,
        reranker_mode=reranker_mode,
        reranker_base_url=effective["reranker_base_url"],
        reranker_api_key_masked=_mask_secret(effective["reranker_api_key"]),
        reranker_has_api_key=bool(effective["reranker_api_key"]),
        reranker_model=effective["reranker_model"],
        rag_confidence_threshold=settings.rag_confidence_threshold,
    )


# ==================== 经营分析看板（租户受限隔离） ====================


@router.get("/dashboard/summary", summary="园区经营与协同运营总览指标")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """返回园区整体出租率、空置率、企业分布、待审批 HITL 及工单统计（入驻企业租户硬隔离）。"""
    if current_user.role == "tenant_user":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="受限租户角色无权查看园区整体经营 KPI 数据",
        )

    units = db.scalars(select(Unit).options(selectinload(Unit.building))).all()
    total_units = len(units)
    leased_units = [u for u in units if u.status == "leased"]
    vacant_units = [u for u in units if u.status == "available"]
    vacant_over_30d = [u for u in vacant_units if u.vacant_days > 30]
    total_area = sum(u.area_sqm for u in units)
    leased_area = sum(u.area_sqm for u in leased_units)
    vacant_area = sum(u.area_sqm for u in vacant_units)
    occupancy_rate = round((leased_area / total_area) * 100.0, 1) if total_area else 0.0
    vacancy_rate = round(100.0 - occupancy_rate, 1) if total_area else 0.0

    tenants = db.scalars(select(Tenant)).all()
    industry_counter = Counter(t.industry for t in tenants)
    monthly_rent_wan = round(sum(t.monthly_rent for t in tenants) / 10_000.0, 2)

    active_leads = db.scalar(select(func.count(Lead.id))) or 0
    total_leasing_tasks = db.scalar(select(func.count(LeasingFollowupTask.id))) or 0
    total_tickets = db.scalar(select(func.count(ServiceTicket.id))) or 0
    active_policies = (
        db.scalar(select(func.count(PolicyDocument.id)).where(PolicyDocument.status == "active"))
        or 0
    )
    total_policies = db.scalar(select(func.count(PolicyDocument.id))) or 0
    open_tickets = (
        db.scalar(
            select(func.count(ServiceTicket.id)).where(
                ServiceTicket.status.notin_(["closed", "cancelled"])
            )
        )
        or 0
    )
    pending_hitl = (
        db.scalar(
            select(func.count(ChatSession.id)).where(ChatSession.status == "waiting_hitl")
        )
        or 0
    )
    total_tool_calls = db.scalar(select(func.count(ToolCallLog.id))) or 0

    building_stats: list[dict[str, Any]] = []
    buildings = db.scalars(select(Building).order_by(Building.code.asc())).all()
    for b in buildings:
        b_units = [u for u in units if u.building_id == b.id]
        b_total_area = sum(u.area_sqm for u in b_units)
        b_leased_area = sum(u.area_sqm for u in b_units if u.status == "leased")
        b_vacant = [u for u in b_units if u.status == "available"]
        building_stats.append(
            {
                "code": b.code,
                "name": b.name,
                "building_type": b.building_type,
                "total_units": len(b_units),
                "vacant_units": len(b_vacant),
                "vacant_over_30d": sum(1 for u in b_vacant if u.vacant_days > 30),
                "total_area_sqm": round(b_total_area, 1),
                "vacant_area_sqm": round(sum(u.area_sqm for u in b_vacant), 1),
                "occupancy_rate": round((b_leased_area / b_total_area) * 100.0, 1)
                if b_total_area
                else 0.0,
            }
        )

    return {
        "total_buildings": len(buildings),
        "total_units": total_units,
        "leased_units": len(leased_units),
        "available_units": len(vacant_units),
        "vacant_over_30d_units": len(vacant_over_30d),
        "total_area_sqm": round(total_area, 1),
        "leased_area_sqm": round(leased_area, 1),
        "vacant_area_sqm": round(vacant_area, 1),
        "occupancy_rate": occupancy_rate,
        "vacancy_rate": vacancy_rate,
        "monthly_rent_wan": monthly_rent_wan,
        "active_tenants": len(tenants),
        "active_leads": active_leads,
        "total_leasing_tasks": total_leasing_tasks,
        "total_tickets": total_tickets,
        "total_policies": total_policies,
        "active_policies": active_policies,
        "open_tickets": open_tickets,
        "pending_hitl": pending_hitl,
        "total_tool_calls": total_tool_calls,
        "industry_distribution": [
            {"industry": k, "count": v} for k, v in industry_counter.most_common()
        ],
        "building_stats": building_stats,
    }


# ==================== 楼宇与空间资产 ====================


@router.get("/buildings", summary="查询园区楼宇列表")
def list_buildings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(Building).order_by(Building.code.asc())).all()
    is_tenant = current_user.role == "tenant_user"
    return [
        {
            "id": b.id,
            "code": b.code,
            "name": b.name,
            "building_type": b.building_type,
            "total_floors": b.total_floors,
            "standard_floor_height_m": b.standard_floor_height_m,
            "floor_load_kn": b.floor_load_kn,
            "allowed_industries": b.allowed_industries or [],
            "property_fee_per_sqm": b.property_fee_per_sqm,
            "base_rent_floor": None if is_tenant else b.base_rent_floor,
            "address": b.address,
            "amenities": b.amenities or [],
        }
        for b in rows
    ]


@router.get("/units", summary="查询空间单元资产列表（支持分页与搜索）")
def list_units(
    response: Response,
    building_code: str | None = Query(default=None),
    unit_status: str | None = Query(default=None, alias="status"),
    min_vacant_days: int | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    base_stmt = select(Unit).join(Building, Unit.building_id == Building.id)
    if unit_status:
        base_stmt = base_stmt.where(Unit.status == unit_status)
    if building_code:
        base_stmt = base_stmt.where(Building.code == building_code)
    if min_vacant_days is not None:
        base_stmt = base_stmt.where(Unit.vacant_days >= min_vacant_days)
    if search and search.strip():
        kw = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(Unit.unit_code.ilike(kw), Building.name.ilike(kw), Building.building_type.ilike(kw))
        )

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = base_stmt.options(selectinload(Unit.building)).order_by(Unit.unit_code.asc())
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    units = db.scalars(stmt).all()
    is_tenant = current_user.role == "tenant_user"
    return [
        {
            "id": u.id,
            "building_id": u.building_id,
            "building_code": u.building.code,
            "building_name": u.building.name,
            "building_type": u.building.building_type,
            "unit_code": u.unit_code,
            "floor": u.floor,
            "area_sqm": u.area_sqm,
            "floor_height_m": u.floor_height_m,
            "load_kn": u.load_kn,
            "list_rent_per_sqm": u.list_rent_per_sqm,
            "floor_rent_per_sqm": None if is_tenant else u.floor_rent_per_sqm,
            "property_fee_per_sqm": u.building.property_fee_per_sqm,
            "status": u.status,
            "vacant_days": u.vacant_days,
            "tags": u.tags or [],
        }
        for u in units
    ]


@router.post("/units", status_code=status.HTTP_201_CREATED, summary="新增空间单元")
def create_unit(
    payload: UnitCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    building = db.get(Building, payload.building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="所属楼宇不存在")
    if db.scalar(select(Unit).where(Unit.unit_code == payload.unit_code)) is not None:
        raise HTTPException(status_code=409, detail=f"空间编号 {payload.unit_code} 已存在")
    unit = Unit(**payload.model_dump(), status="available")
    db.add(unit)
    db.commit()
    db.refresh(unit)
    return {"id": unit.id, "unit_code": unit.unit_code, "status": unit.status}


# ==================== 招商线索与跟进任务（租户禁止访问） ====================


@router.get("/leads", summary="查询企业招商需求线索列表（支持分页与搜索）")
def list_leads(
    response: Response,
    search: str | None = Query(default=None),
    lead_status: str | None = Query(default=None, alias="status"),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> list[dict[str, Any]]:
    base_stmt = select(Lead)
    if lead_status:
        base_stmt = base_stmt.where(Lead.status == lead_status)
    if search and search.strip():
        kw = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(Lead.company_name.ilike(kw), Lead.industry.ilike(kw), Lead.contact_name.ilike(kw))
        )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = base_stmt.order_by(Lead.id.asc())
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": ld.id,
            "company_name": ld.company_name,
            "industry": ld.industry,
            "contact_name": ld.contact_name,
            "contact_phone": ld.contact_phone,
            "required_area_sqm": ld.required_area_sqm,
            "budget_per_sqm": ld.budget_per_sqm,
            "min_floor_height_m": ld.min_floor_height_m,
            "min_load_kn": ld.min_load_kn,
            "desired_lease_months": ld.desired_lease_months,
            "qualifications": ld.qualifications or [],
            "headcount": ld.headcount,
            "expected_move_in_date": str(ld.expected_move_in_date),
            "special_requirements": ld.special_requirements,
            "status": ld.status,
        }
        for ld in rows
    ]


@router.post("/leads", status_code=status.HTTP_201_CREATED, summary="录入新企业招商需求")
def create_lead(
    payload: LeadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    lead = Lead(**payload.model_dump(), assigned_user_id=current_user.id, status="new")
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return {"id": lead.id, "company_name": lead.company_name, "status": lead.status}


@router.get("/leasing-tasks", summary="查询已确认写入的招商跟进任务列表（支持分页与搜索）")
def list_leasing_tasks(
    response: Response,
    search: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> list[dict[str, Any]]:
    base_stmt = select(LeasingFollowupTask)
    if search and search.strip():
        kw = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                LeasingFollowupTask.task_no.ilike(kw),
                LeasingFollowupTask.company_name.ilike(kw),
                LeasingFollowupTask.unit_code.ilike(kw),
            )
        )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = base_stmt.order_by(LeasingFollowupTask.id.desc())
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": t.id,
            "task_no": t.task_no,
            "lead_id": t.lead_id,
            "company_name": t.company_name,
            "unit_code": t.unit_code,
            "followup_time": t.followup_time,
            "assignee_name": t.assignee_name,
            "proposed_rent_per_sqm": t.proposed_rent_per_sqm,
            "lease_months": t.lease_months,
            "free_months": t.free_months,
            "notes": t.notes,
            "status": t.status,
            "created_by": t.created_by,
            "created_at": t.created_at.isoformat() if t.created_at else "",
        }
        for t in rows
    ]


# ==================== 在园企业档案 ====================


@router.get("/tenants", summary="查询在园企业档案列表（支持分页与搜索）")
def list_tenants(
    response: Response,
    search: str | None = Query(default=None),
    industry: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    base_stmt = select(Tenant).join(Unit, Tenant.unit_id == Unit.id)
    if current_user.role == "tenant_user":
        base_stmt = base_stmt.where(Tenant.id == current_user.tenant_id)
    if industry:
        base_stmt = base_stmt.where(Tenant.industry == industry)
    if search and search.strip():
        kw = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                Tenant.company_name.ilike(kw),
                Tenant.industry.ilike(kw),
                Unit.unit_code.ilike(kw),
                Tenant.contact_name.ilike(kw),
            )
        )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        base_stmt.options(selectinload(Tenant.unit).selectinload(Unit.building))
        .order_by(Tenant.id.asc())
    )
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    tenants = db.scalars(stmt).all()
    return [
        {
            "id": t.id,
            "company_name": t.company_name,
            "industry": t.industry,
            "qualifications": t.qualifications or [],
            "enterprise_tier": t.enterprise_tier,
            "contact_name": t.contact_name,
            "contact_phone": t.contact_phone,
            "headcount": t.headcount,
            "annual_revenue_wan": t.annual_revenue_wan,
            "tax_contribution_wan": t.tax_contribution_wan,
            "unit_id": t.unit_id,
            "unit_code": t.unit.unit_code,
            "building_name": t.unit.building.name,
            "area_sqm": t.unit.area_sqm,
            "lease_start_date": str(t.lease_start_date),
            "lease_end_date": str(t.lease_end_date),
            "days_until_expiry": (t.lease_end_date - date.today()).days,
            "monthly_rent": t.monthly_rent,
            "property_fee_monthly": t.property_fee_monthly,
            "property_service_scope": t.property_service_scope or [],
            "property_service_excluded": t.property_service_excluded or [],
            "expansion_signal": t.expansion_signal,
            "expansion_note": t.expansion_note,
            "status": t.status,
        }
        for t in tenants
    ]


# ==================== 统一企业服务工单中心 ====================


@router.get("/tickets", summary="查询统一企业服务工单中心（支持分页与搜索）")
def list_service_tickets(
    response: Response,
    ticket_type: str | None = Query(default=None),
    ticket_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    base_stmt = select(ServiceTicket)
    if current_user.role == "tenant_user":
        base_stmt = base_stmt.where(ServiceTicket.enterprise_id == current_user.tenant_id)
    if ticket_type:
        base_stmt = base_stmt.where(ServiceTicket.ticket_type == ticket_type)
    if ticket_status:
        base_stmt = base_stmt.where(ServiceTicket.status == ticket_status)
    if search and search.strip():
        kw = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                ServiceTicket.ticket_no.ilike(kw),
                ServiceTicket.company_name.ilike(kw),
                ServiceTicket.unit_code.ilike(kw),
                ServiceTicket.title.ilike(kw),
            )
        )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = base_stmt.order_by(ServiceTicket.id.desc())
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": tk.id,
            "ticket_no": tk.ticket_no,
            "ticket_type": tk.ticket_type,
            "enterprise_id": tk.enterprise_id,
            "company_name": tk.company_name,
            "unit_code": tk.unit_code,
            "category": tk.category,
            "title": tk.title,
            "description": tk.description,
            "priority": tk.priority,
            "status": tk.status,
            "assignee_name": tk.assignee_name,
            "assignee_group": tk.assignee_group,
            "sla_hours": tk.sla_hours,
            "due_at": tk.due_at.isoformat() if tk.due_at else "",
            "verified_in_scope": tk.verified_in_scope,
            "verification_note": tk.verification_note,
            "resolution_summary": tk.resolution_summary,
            "created_by": tk.created_by,
            "assigned_by": tk.assigned_by,
            "closed_by": tk.closed_by,
            "created_at": tk.created_at.isoformat() if tk.created_at else "",
        }
        for tk in rows
    ]


# ==================== 工具调用日志与审计账本 ====================


@router.get("/tool-logs", summary="查询 PostgreSQL 持久化 MCP 工具调用日志")
def list_tool_call_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(ToolCallLog).order_by(ToolCallLog.id.desc()).limit(limit)).all()
    return [
        {
            "id": r.id,
            "thread_id": r.thread_id,
            "agent_name": r.agent_name,
            "tool_name": r.tool_name,
            "risk_level": r.risk_level,
            "operator_username": r.operator_username,
            "operator_role": r.operator_role,
            "arguments_json": r.arguments_json or {},
            "result_summary": r.result_summary,
            "status": r.status,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


@router.get("/audit-logs", summary="查询人工审批、写操作与应急红线审计账本")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return [
        {
            "id": r.id,
            "thread_id": r.thread_id,
            "action_type": r.action_type,
            "risk_level": r.risk_level,
            "tool_name": r.tool_name,
            "operator_username": r.operator_username,
            "approver_username": r.approver_username,
            "decision": r.decision,
            "reason": r.reason,
            "idempotency_key": r.idempotency_key,
            "target_ref": r.target_ref,
            "arguments_snapshot": r.arguments_snapshot or {},
            "execution_status": r.execution_status,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


# ==================== 系统模型只读配置与连通性测试（以 .env 为唯一源） ====================


@router.get(
    "/settings",
    response_model=RuntimeSettingsOut,
    summary="只读获取根目录 .env 生效的模型/向量/精排运行配置",
)
def get_runtime_settings(
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> RuntimeSettingsOut:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    return _build_settings_out(settings, db)


@router.post(
    "/settings/test-models",
    response_model=ModelConnectivityResponse,
    summary="一键实测 .env 中 LLM / Embedding / Reranker 外部接口连通性与耗时",
)
def test_models_connectivity(
    request: Request,
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> ModelConnectivityResponse:
    llm_client = request.app.state.llm_client
    rag_service = request.app.state.rag_service
    results = [
        ModelConnectivityItem(**llm_client.test_connection()),
        ModelConnectivityItem(**rag_service.embedding.test_connection()),
        ModelConnectivityItem(**rag_service.reranker.test_connection()),
    ]
    if any(r.status == "error" for r in results):
        overall: Literal["connected", "local_only", "degraded"] = "degraded"
    elif any(r.status == "connected" for r in results):
        overall = "connected"
    else:
        overall = "local_only"
    return ModelConnectivityResponse(config_source=".env", overall_status=overall, results=results)
