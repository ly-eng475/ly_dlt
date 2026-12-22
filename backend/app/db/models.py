"""星河智谷产业园核心业务 ORM 数据模型（兼容 PostgreSQL 与 SQLite）。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """园区工作人员账号与 RBAC 角色表。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(32), index=True)
    department: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Building(Base):
    """园区楼宇基础档案表。"""

    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    building_type: Mapped[str] = mapped_column(String(64))
    total_floors: Mapped[int] = mapped_column(Integer)
    standard_floor_height_m: Mapped[float] = mapped_column(Float)
    floor_load_kn: Mapped[float] = mapped_column(Float)
    allowed_industries: Mapped[list[str]] = mapped_column(JSON, default=list)
    property_fee_per_sqm: Mapped[float] = mapped_column(Float)
    base_rent_floor: Mapped[float] = mapped_column(Float)
    address: Mapped[str] = mapped_column(String(256))
    amenities: Mapped[list[str]] = mapped_column(JSON, default=list)

    units: Mapped[list[Unit]] = relationship("Unit", back_populates="building")


class Unit(Base):
    """园区可租与已租房源资产表。"""

    __tablename__ = "units"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"), index=True)
    unit_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    floor: Mapped[int] = mapped_column(Integer)
    area_sqm: Mapped[float] = mapped_column(Float)
    floor_height_m: Mapped[float] = mapped_column(Float)
    load_kn: Mapped[float] = mapped_column(Float)
    list_rent_per_sqm: Mapped[float] = mapped_column(Float)
    floor_rent_per_sqm: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), default="available", index=True)
    locked_by_lead_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    building: Mapped[Building] = relationship("Building", back_populates="units")


class Lead(Base):
    """意向企业招商线索表。"""

    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String(128), index=True)
    industry: Mapped[str] = mapped_column(String(64), index=True)
    contact_name: Mapped[str] = mapped_column(String(64))
    contact_phone: Mapped[str] = mapped_column(String(32))
    required_area_sqm: Mapped[float] = mapped_column(Float)
    budget_per_sqm: Mapped[float] = mapped_column(Float)
    min_floor_height_m: Mapped[float] = mapped_column(Float, default=3.5)
    min_load_kn: Mapped[float] = mapped_column(Float, default=3.0)
    qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    headcount: Mapped[int] = mapped_column(Integer, default=30)
    expected_move_in_date: Mapped[date] = mapped_column(Date)
    special_requirements: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="new", index=True)
    assigned_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class PolicyDocument(Base):
    """产业政策知识库元数据与原文表。"""

    __tablename__ = "policy_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), index=True)
    applicable_industries: Mapped[list[str]] = mapped_column(JSON, default=list)
    applicable_qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    applicable_building_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    max_subsidy_amount: Mapped[float] = mapped_column(Float, default=0.0)
    subsidy_rate: Mapped[float] = mapped_column(Float, default=0.0)
    effective_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    source_filename: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WorkflowRun(Base):
    """LangGraph 多 Agent 工作流执行记录与 HITL 审批状态表。"""

    __tablename__ = "workflow_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    workflow_type: Mapped[str] = mapped_column(String(32), index=True)
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    current_node: Mapped[str] = mapped_column(String(64), default="")
    pending_gate: Mapped[str | None] = mapped_column(String(64), nullable=True)
    required_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pending_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    proposal_markdown: Mapped[str] = mapped_column(Text, default="")
    trace_events: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class Tenant(Base):
    """在园企业全生命周期档案表。"""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    industry: Mapped[str] = mapped_column(String(64), index=True)
    qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    contact_name: Mapped[str] = mapped_column(String(64))
    contact_phone: Mapped[str] = mapped_column(String(32))
    headcount: Mapped[int] = mapped_column(Integer, default=30)
    annual_revenue_wan: Mapped[float] = mapped_column(Float, default=0.0)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    lease_start_date: Mapped[date] = mapped_column(Date)
    lease_end_date: Mapped[date] = mapped_column(Date, index=True)
    monthly_rent: Mapped[float] = mapped_column(Float)
    property_fee_monthly: Mapped[float] = mapped_column(Float)
    expansion_signal: Mapped[bool] = mapped_column(Boolean, default=False)
    expansion_note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    unit: Mapped[Unit] = relationship("Unit")


class WorkOrder(Base):
    """跨部门入驻交付工单与日常企服工单表。"""

    __tablename__ = "work_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    order_type: Mapped[str] = mapped_column(String(32), index=True)
    category: Mapped[str] = mapped_column(String(64))
    department: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(32), default="todo", index=True)
    sla_hours: Mapped[int] = mapped_column(Integer, default=48)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    depends_on_order_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lead_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    tenant_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    assignee_name: Mapped[str] = mapped_column(String(64), default="")
    sop_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TenantAlert(Base):
    """在园租户巡检预警表（合同临期、政策机会、扩租信号）。"""

    __tablename__ = "tenant_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    alert_type: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    workflow_thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    tenant: Mapped[Tenant] = relationship("Tenant")


class SystemSetting(Base):
    """系统运行时可持久化配置表（模型接入参数与巡检配置）。"""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
