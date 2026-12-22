"""楼宇房源、招商线索、在园租户、运营总览与系统设置基础 CRUD 路由。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.security import get_current_user, require_roles
from app.db.models import (
    Building,
    Lead,
    PolicyDocument,
    SystemSetting,
    Tenant,
    TenantAlert,
    Unit,
    User,
    WorkOrder,
    WorkflowRun,
)
from app.db.session import get_db

router = APIRouter(prefix="/api/v1", tags=["园区基础业务"])


# ==================== Pydantic Schema ====================


class BuildingOut(BaseModel):
    id: int
    code: str
    name: str
    building_type: str
    total_floors: int
    standard_floor_height_m: float
    floor_load_kn: float
    allowed_industries: list[str]
    property_fee_per_sqm: float
    base_rent_floor: float
    address: str
    amenities: list[str]


class UnitOut(BaseModel):
    id: int
    building_id: int
    building_code: str
    building_name: str
    building_type: str
    unit_code: str
    floor: int
    area_sqm: float
    floor_height_m: float
    load_kn: float
    list_rent_per_sqm: float
    floor_rent_per_sqm: float
    property_fee_per_sqm: float
    status: str
    locked_by_lead_id: int | None
    tags: list[str]


class UnitCreate(BaseModel):
    building_id: int
    unit_code: str = Field(min_length=2, max_length=32)
    floor: int = Field(ge=1)
    area_sqm: float = Field(gt=0)
    floor_height_m: float = Field(gt=0)
    load_kn: float = Field(gt=0)
    list_rent_per_sqm: float = Field(gt=0)
    floor_rent_per_sqm: float = Field(gt=0)
    status: Literal["available", "reserved", "leased"] = "available"
    tags: list[str] = Field(default_factory=list)


class UnitUpdate(BaseModel):
    list_rent_per_sqm: float | None = Field(default=None, gt=0)
    floor_rent_per_sqm: float | None = Field(default=None, gt=0)
    status: Literal["available", "reserved", "leased"] | None = None
    locked_by_lead_id: int | None = None
    tags: list[str] | None = None


class LeadOut(BaseModel):
    id: int
    company_name: str
    industry: str
    contact_name: str
    contact_phone: str
    required_area_sqm: float
    budget_per_sqm: float
    min_floor_height_m: float
    min_load_kn: float
    qualifications: list[str]
    headcount: int
    expected_move_in_date: date
    special_requirements: str
    status: str
    assigned_user_id: int | None


class LeadCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    industry: str = Field(min_length=1, max_length=64)
    contact_name: str = Field(min_length=1, max_length=64)
    contact_phone: str = Field(min_length=4, max_length=32)
    required_area_sqm: float = Field(gt=0)
    budget_per_sqm: float = Field(gt=0)
    min_floor_height_m: float = Field(default=3.5, gt=0)
    min_load_kn: float = Field(default=3.0, gt=0)
    qualifications: list[str] = Field(default_factory=list)
    headcount: int = Field(default=30, ge=1)
    expected_move_in_date: date
    special_requirements: str = ""


class LeadUpdate(BaseModel):
    budget_per_sqm: float | None = Field(default=None, gt=0)
    required_area_sqm: float | None = Field(default=None, gt=0)
    qualifications: list[str] | None = None
    special_requirements: str | None = None
    status: str | None = None


class TenantOut(BaseModel):
    id: int
    company_name: str
    industry: str
    qualifications: list[str]
    contact_name: str
    contact_phone: str
    headcount: int
    annual_revenue_wan: float
    unit_id: int
    unit_code: str
    building_name: str
    area_sqm: float
    lease_start_date: date
    lease_end_date: date
    days_until_expiry: int
    monthly_rent: float
    property_fee_monthly: float
    expansion_signal: bool
    expansion_note: str
    status: str


class TenantCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    industry: str
    qualifications: list[str] = Field(default_factory=list)
    contact_name: str
    contact_phone: str
    headcount: int = Field(default=30, ge=1)
    annual_revenue_wan: float = Field(default=0.0, ge=0)
    unit_id: int
    lease_start_date: date
    lease_end_date: date
    monthly_rent: float = Field(gt=0)
    property_fee_monthly: float = Field(ge=0)
    expansion_signal: bool = False
    expansion_note: str = ""


class TenantUpdate(BaseModel):
    headcount: int | None = Field(default=None, ge=1)
    annual_revenue_wan: float | None = Field(default=None, ge=0)
    lease_end_date: date | None = None
    expansion_signal: bool | None = None
    expansion_note: str | None = None
    status: Literal["onboarding", "active", "renewing", "exited"] | None = None


class DashboardSummary(BaseModel):
    total_units: int
    available_units: int
    leased_units: int
    occupancy_rate: float
    active_leads: int
    total_policies: int
    active_tenants: int
    pending_approvals: int
    open_alerts: int
    open_workorders: int


class RuntimeSettingsOut(BaseModel):
    llm_mode: Literal["external", "local"]
    llm_engine_label: str
    llm_base_url: str
    llm_api_key_masked: str
    llm_has_api_key: bool
    llm_model: str
    embedding_base_url: str
    embedding_api_key_masked: str
    embedding_has_api_key: bool
    embedding_model: str
    embedding_dim: int


class RuntimeSettingsUpdate(BaseModel):
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    embedding_model: str | None = None


# ==================== 辅助函数 ====================


def _mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}****{secret[-4:]}"


def get_effective_runtime_config(settings: Settings, db: Session) -> dict[str, str]:
    """合并环境变量与数据库 SystemSetting 覆盖项，得到实时生效的模型接入配置。"""
    rows = db.scalars(select(SystemSetting)).all()
    overrides = {row.key: row.value for row in rows}
    return {
        "llm_base_url": overrides.get("llm_base_url", settings.llm_base_url).strip(),
        "llm_api_key": overrides.get("llm_api_key", settings.llm_api_key).strip(),
        "llm_model": overrides.get("llm_model", settings.llm_model).strip() or "deepseek-chat",
        "embedding_base_url": overrides.get("embedding_base_url", settings.embedding_base_url).strip(),
        "embedding_api_key": overrides.get("embedding_api_key", settings.embedding_api_key).strip(),
        "embedding_model": overrides.get("embedding_model", settings.embedding_model).strip()
        or "text-embedding-v3",
    }


def _serialize_unit(unit: Unit) -> UnitOut:
    building = unit.building
    return UnitOut(
        id=unit.id,
        building_id=unit.building_id,
        building_code=building.code,
        building_name=building.name,
        building_type=building.building_type,
        unit_code=unit.unit_code,
        floor=unit.floor,
        area_sqm=unit.area_sqm,
        floor_height_m=unit.floor_height_m,
        load_kn=unit.load_kn,
        list_rent_per_sqm=unit.list_rent_per_sqm,
        floor_rent_per_sqm=unit.floor_rent_per_sqm,
        property_fee_per_sqm=building.property_fee_per_sqm,
        status=unit.status,
        locked_by_lead_id=unit.locked_by_lead_id,
        tags=unit.tags or [],
    )


def _serialize_lead(lead: Lead) -> LeadOut:
    return LeadOut(
        id=lead.id,
        company_name=lead.company_name,
        industry=lead.industry,
        contact_name=lead.contact_name,
        contact_phone=lead.contact_phone,
        required_area_sqm=lead.required_area_sqm,
        budget_per_sqm=lead.budget_per_sqm,
        min_floor_height_m=lead.min_floor_height_m,
        min_load_kn=lead.min_load_kn,
        qualifications=lead.qualifications or [],
        headcount=lead.headcount,
        expected_move_in_date=lead.expected_move_in_date,
        special_requirements=lead.special_requirements,
        status=lead.status,
        assigned_user_id=lead.assigned_user_id,
    )


def _serialize_tenant(tenant: Tenant) -> TenantOut:
    unit = tenant.unit
    building = unit.building
    remaining_days = (tenant.lease_end_date - date.today()).days
    return TenantOut(
        id=tenant.id,
        company_name=tenant.company_name,
        industry=tenant.industry,
        qualifications=tenant.qualifications or [],
        contact_name=tenant.contact_name,
        contact_phone=tenant.contact_phone,
        headcount=tenant.headcount,
        annual_revenue_wan=tenant.annual_revenue_wan,
        unit_id=tenant.unit_id,
        unit_code=unit.unit_code,
        building_name=building.name,
        area_sqm=unit.area_sqm,
        lease_start_date=tenant.lease_start_date,
        lease_end_date=tenant.lease_end_date,
        days_until_expiry=remaining_days,
        monthly_rent=tenant.monthly_rent,
        property_fee_monthly=tenant.property_fee_monthly,
        expansion_signal=tenant.expansion_signal,
        expansion_note=tenant.expansion_note,
        status=tenant.status,
    )


# ==================== 仪表盘总览 ====================


@router.get("/dashboard/summary", response_model=DashboardSummary, summary="园区运营核心指标总览")
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    """实时聚合房源出租率、线索数、政策数、待审批卡点、预警与开放工单统计。"""
    total_units = db.scalar(select(func.count(Unit.id))) or 0
    available_units = db.scalar(select(func.count(Unit.id)).where(Unit.status == "available")) or 0
    leased_units = db.scalar(select(func.count(Unit.id)).where(Unit.status == "leased")) or 0
    occupancy_rate = round((leased_units / total_units) * 100, 1) if total_units else 0.0

    active_leads = (
        db.scalar(select(func.count(Lead.id)).where(Lead.status != "closed")) or 0
    )
    total_policies = (
        db.scalar(select(func.count(PolicyDocument.id)).where(PolicyDocument.status == "active"))
        or 0
    )
    active_tenants = (
        db.scalar(select(func.count(Tenant.id)).where(Tenant.status != "exited")) or 0
    )
    pending_approvals = (
        db.scalar(
            select(func.count(WorkflowRun.id)).where(WorkflowRun.status == "waiting_approval")
        )
        or 0
    )
    open_alerts = (
        db.scalar(
            select(func.count(TenantAlert.id)).where(TenantAlert.status.in_(["open", "in_review"]))
        )
        or 0
    )
    open_workorders = (
        db.scalar(select(func.count(WorkOrder.id)).where(WorkOrder.status != "done")) or 0
    )

    return DashboardSummary(
        total_units=total_units,
        available_units=available_units,
        leased_units=leased_units,
        occupancy_rate=occupancy_rate,
        active_leads=active_leads,
        total_policies=total_policies,
        active_tenants=active_tenants,
        pending_approvals=pending_approvals,
        open_alerts=open_alerts,
        open_workorders=open_workorders,
    )


# ==================== 楼宇与房源 ====================


@router.get("/buildings", response_model=list[BuildingOut], summary="查询园区楼宇列表")
def list_buildings(db: Session = Depends(get_db)) -> list[BuildingOut]:
    rows = db.scalars(select(Building).order_by(Building.code.asc())).all()
    return [
        BuildingOut(
            id=b.id,
            code=b.code,
            name=b.name,
            building_type=b.building_type,
            total_floors=b.total_floors,
            standard_floor_height_m=b.standard_floor_height_m,
            floor_load_kn=b.floor_load_kn,
            allowed_industries=b.allowed_industries or [],
            property_fee_per_sqm=b.property_fee_per_sqm,
            base_rent_floor=b.base_rent_floor,
            address=b.address,
            amenities=b.amenities or [],
        )
        for b in rows
    ]


@router.get("/units", response_model=list[UnitOut], summary="查询房源资产列表")
def list_units(
    building_code: str | None = Query(default=None),
    unit_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[UnitOut]:
    stmt = select(Unit).options(selectinload(Unit.building)).order_by(Unit.unit_code.asc())
    if unit_status:
        stmt = stmt.where(Unit.status == unit_status)
    units = db.scalars(stmt).all()
    if building_code:
        units = [u for u in units if u.building.code == building_code]
    return [_serialize_unit(u) for u in units]


@router.post(
    "/units",
    response_model=UnitOut,
    status_code=status.HTTP_201_CREATED,
    summary="新增房源资产",
)
def create_unit(
    payload: UnitCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "leasing_manager")),
) -> UnitOut:
    building = db.get(Building, payload.building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="所属楼宇不存在")
    exists = db.scalar(select(Unit).where(Unit.unit_code == payload.unit_code))
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"房源编号 {payload.unit_code} 已存在")

    unit = Unit(**payload.model_dump())
    db.add(unit)
    db.commit()
    db.refresh(unit)
    unit = db.scalar(select(Unit).options(selectinload(Unit.building)).where(Unit.id == unit.id))
    assert unit is not None
    return _serialize_unit(unit)


@router.patch("/units/{unit_id}", response_model=UnitOut, summary="更新房源信息与状态")
def update_unit(
    unit_id: int,
    payload: UnitUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "leasing_manager", "service_specialist")),
) -> UnitOut:
    unit = db.scalar(select(Unit).options(selectinload(Unit.building)).where(Unit.id == unit_id))
    if unit is None:
        raise HTTPException(status_code=404, detail="房源不存在")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(unit, field, value)
    db.commit()
    db.refresh(unit)
    return _serialize_unit(unit)


# ==================== 招商线索 ====================


@router.get("/leads", response_model=list[LeadOut], summary="查询招商线索列表")
def list_leads(
    lead_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[LeadOut]:
    stmt = select(Lead).order_by(Lead.id.desc())
    if lead_status:
        stmt = stmt.where(Lead.status == lead_status)
    return [_serialize_lead(item) for item in db.scalars(stmt).all()]


@router.post(
    "/leads",
    response_model=LeadOut,
    status_code=status.HTTP_201_CREATED,
    summary="录入新招商线索",
)
def create_lead(
    payload: LeadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "leasing_manager")),
) -> LeadOut:
    lead = Lead(**payload.model_dump(), assigned_user_id=current_user.id, status="new")
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return _serialize_lead(lead)


@router.get("/leads/{lead_id}", response_model=LeadOut, summary="查询单条招商线索详情")
def get_lead(lead_id: int, db: Session = Depends(get_db)) -> LeadOut:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="招商线索不存在")
    return _serialize_lead(lead)


@router.patch("/leads/{lead_id}", response_model=LeadOut, summary="更新招商线索信息")
def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "leasing_manager")),
) -> LeadOut:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="招商线索不存在")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(lead, field, value)
    db.commit()
    db.refresh(lead)
    return _serialize_lead(lead)


# ==================== 在园租户档案 ====================


@router.get("/tenants", response_model=list[TenantOut], summary="查询在园租户档案列表")
def list_tenants(db: Session = Depends(get_db)) -> list[TenantOut]:
    stmt = (
        select(Tenant)
        .options(selectinload(Tenant.unit).selectinload(Unit.building))
        .order_by(Tenant.lease_end_date.asc())
    )
    return [_serialize_tenant(t) for t in db.scalars(stmt).all()]


@router.get("/tenants/{tenant_id}", response_model=TenantOut, summary="查询在园租户详情")
def get_tenant(tenant_id: int, db: Session = Depends(get_db)) -> TenantOut:
    stmt = (
        select(Tenant)
        .options(selectinload(Tenant.unit).selectinload(Unit.building))
        .where(Tenant.id == tenant_id)
    )
    tenant = db.scalar(stmt)
    if tenant is None:
        raise HTTPException(status_code=404, detail="在园租户不存在")
    return _serialize_tenant(tenant)


@router.post(
    "/tenants",
    response_model=TenantOut,
    status_code=status.HTTP_201_CREATED,
    summary="新增在园租户档案",
)
def create_tenant(
    payload: TenantCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "service_specialist", "leasing_manager")),
) -> TenantOut:
    unit = db.get(Unit, payload.unit_id)
    if unit is None:
        raise HTTPException(status_code=404, detail="关联房源不存在")
    exists = db.scalar(select(Tenant).where(Tenant.company_name == payload.company_name))
    if exists is not None:
        raise HTTPException(status_code=409, detail="该企业档案已存在")
    tenant = Tenant(**payload.model_dump(), status="active")
    unit.status = "leased"
    db.add(tenant)
    db.commit()
    stmt = (
        select(Tenant)
        .options(selectinload(Tenant.unit).selectinload(Unit.building))
        .where(Tenant.id == tenant.id)
    )
    loaded = db.scalar(stmt)
    assert loaded is not None
    return _serialize_tenant(loaded)


@router.patch("/tenants/{tenant_id}", response_model=TenantOut, summary="更新在园租户档案")
def update_tenant(
    tenant_id: int,
    payload: TenantUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "service_specialist")),
) -> TenantOut:
    stmt = (
        select(Tenant)
        .options(selectinload(Tenant.unit).selectinload(Unit.building))
        .where(Tenant.id == tenant_id)
    )
    tenant = db.scalar(stmt)
    if tenant is None:
        raise HTTPException(status_code=404, detail="在园租户不存在")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(tenant, field, value)
    db.commit()
    db.refresh(tenant)
    return _serialize_tenant(tenant)


# ==================== 运行时模型与系统设置 ====================


def _build_settings_out(settings: Settings, db: Session) -> RuntimeSettingsOut:
    effective = get_effective_runtime_config(settings, db)
    llm_mode: Literal["external", "local"] = (
        "external" if (effective["llm_api_key"] and effective["llm_base_url"]) else "local"
    )
    return RuntimeSettingsOut(
        llm_mode=llm_mode,
        llm_engine_label="外部大模型 API" if llm_mode == "external" else "内置本地引擎",
        llm_base_url=effective["llm_base_url"],
        llm_api_key_masked=_mask_secret(effective["llm_api_key"]),
        llm_has_api_key=bool(effective["llm_api_key"]),
        llm_model=effective["llm_model"],
        embedding_base_url=effective["embedding_base_url"],
        embedding_api_key_masked=_mask_secret(effective["embedding_api_key"]),
        embedding_has_api_key=bool(effective["embedding_api_key"]),
        embedding_model=effective["embedding_model"],
        embedding_dim=settings.embedding_dim,
    )


@router.get("/settings", response_model=RuntimeSettingsOut, summary="获取大模型与系统运行配置")
def get_runtime_settings(
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> RuntimeSettingsOut:
    """返回当前生效的大模型与 Embedding 配置（密钥脱敏展示）。"""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    return _build_settings_out(settings, db)


@router.put("/settings", response_model=RuntimeSettingsOut, summary="更新大模型与系统运行配置")
def update_runtime_settings(
    payload: RuntimeSettingsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> RuntimeSettingsOut:
    """园区管理员在线更新 OpenAI 兼容 LLM 与 Embedding 接入参数。"""
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        if value is None:
            continue
        existing = db.get(SystemSetting, key)
        if existing is None:
            db.add(SystemSetting(key=key, value=value.strip()))
        else:
            existing.value = value.strip()
    db.commit()
    settings = getattr(request.app.state, "settings", None) or get_settings()
    return _build_settings_out(settings, db)
