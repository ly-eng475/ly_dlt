"""园区智营罗盘（ParkOps Agent）核心业务 ORM 数据模型（兼容 PostgreSQL 与 SQLite）。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """园区工作人员与入驻企业受限租户账号表（4 类 RBAC 角色）。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(32), index=True)
    department: Mapped[str] = mapped_column(String(64))
    tenant_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Building(Base):
    """园区楼宇资产档案表。"""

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
    """园区空间单元表（含空置天数 vacant_days，支撑空置超 30 天分析与筛选）。"""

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
    vacant_days: Mapped[int] = mapped_column(Integer, default=0, index=True)
    locked_by_lead_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    building: Mapped[Building] = relationship("Building", back_populates="units")


class Tenant(Base):
    """在园企业 CRM 档案表（含行业、资质、营收、承租房源与物业维保范围边界）。"""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    industry: Mapped[str] = mapped_column(String(64), index=True)
    qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    enterprise_tier: Mapped[str] = mapped_column(String(32), default="成长型")
    contact_name: Mapped[str] = mapped_column(String(64))
    contact_phone: Mapped[str] = mapped_column(String(32))
    headcount: Mapped[int] = mapped_column(Integer, default=30)
    annual_revenue_wan: Mapped[float] = mapped_column(Float, default=0.0)
    tax_contribution_wan: Mapped[float] = mapped_column(Float, default=0.0)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    lease_start_date: Mapped[date] = mapped_column(Date)
    lease_end_date: Mapped[date] = mapped_column(Date, index=True)
    monthly_rent: Mapped[float] = mapped_column(Float)
    property_fee_monthly: Mapped[float] = mapped_column(Float)
    property_service_scope: Mapped[list[str]] = mapped_column(JSON, default=list)
    property_service_excluded: Mapped[list[str]] = mapped_column(JSON, default=list)
    expansion_signal: Mapped[bool] = mapped_column(Boolean, default=False)
    expansion_note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    unit: Mapped[Unit] = relationship("Unit")


class Lead(Base):
    """企业选址与扩租招商需求线索表（EnterpriseRequirements）。"""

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
    desired_lease_months: Mapped[int] = mapped_column(Integer, default=36)
    preferred_building_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    headcount: Mapped[int] = mapped_column(Integer, default=40)
    expected_move_in_date: Mapped[date] = mapped_column(Date)
    special_requirements: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="new", index=True)
    assigned_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class LeasingFollowupTask(Base):
    """招商跟进任务表（L1 本人确认后写入老 CRM）。"""

    __tablename__ = "leasing_followup_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True, index=True)
    company_name: Mapped[str] = mapped_column(String(128))
    unit_code: Mapped[str] = mapped_column(String(32))
    followup_time: Mapped[str] = mapped_column(String(64))
    assignee_name: Mapped[str] = mapped_column(String(64))
    proposed_rent_per_sqm: Mapped[float] = mapped_column(Float)
    lease_months: Mapped[int] = mapped_column(Integer, default=36)
    free_months: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="scheduled", index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ServiceTicket(Base):
    """统一企业服务工单中心（以 ticket_type 区分政策申请 / 企服诉求 / 故障报修）。"""

    __tablename__ = "service_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    ticket_type: Mapped[str] = mapped_column(String(32), index=True)
    enterprise_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    company_name: Mapped[str] = mapped_column(String(128))
    unit_code: Mapped[str] = mapped_column(String(32), default="")
    category: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    assignee_name: Mapped[str] = mapped_column(String(64), default="")
    assignee_group: Mapped[str] = mapped_column(String(64), default="")
    sla_hours: Mapped[int] = mapped_column(Integer, default=24)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_in_scope: Mapped[bool] = mapped_column(Boolean, default=True)
    verification_note: Mapped[str] = mapped_column(Text, default="")
    resolution_summary: Mapped[str] = mapped_column(Text, default="")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    assigned_by: Mapped[str] = mapped_column(String(64), default="")
    closed_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class PolicyDocument(Base):
    """Policy RAG 知识库文档元数据表（4 大类 + 有效期 + 权限可见性）。"""

    __tablename__ = "policy_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    doc_type: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    visibility: Mapped[str] = mapped_column(String(32), default="public", index=True)
    version: Mapped[str] = mapped_column(String(32), default="v2026.1")
    applicable_industries: Mapped[list[str]] = mapped_column(JSON, default=list)
    applicable_qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    applicable_building_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    max_subsidy_amount: Mapped[float] = mapped_column(Float, default=0.0)
    subsidy_rate: Mapped[float] = mapped_column(Float, default=0.0)
    effective_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    source_filename: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    parent_chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    child_chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    parent_chunks: Mapped[list[PolicyParentChunk]] = relationship(
        "PolicyParentChunk", back_populates="policy", cascade="all, delete-orphan"
    )


class PolicyParentChunk(Base):
    """Policy RAG 父块存储表（子块在 Milvus 召回后按 parent_id 还原完整父块上下文）。"""

    __tablename__ = "policy_parent_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policy_documents.id"), index=True)
    parent_index: Mapped[int] = mapped_column(Integer)
    section_title: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)

    policy: Mapped[PolicyDocument] = relationship("PolicyDocument", back_populates="parent_chunks")


class ChatSession(Base):
    """多轮 AI 协同对话与 LangGraph 审批任务持久化表。"""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(64), index=True)
    user_role: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(200), default="新协同会话")
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    active_agents: Mapped[list[str]] = mapped_column(JSON, default=list)
    pipeline_stage: Mapped[str] = mapped_column(String(64), default="idle")
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    pending_hitl: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    pending_risk_level: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    required_approver_role: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    trace_events: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class ToolCallLog(Base):
    """FastMCP 工具调用全量持久化日志表（PostgreSQL 审计可追溯）。"""

    __tablename__ = "tool_call_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    agent_name: Mapped[str] = mapped_column(String(64), index=True)
    tool_name: Mapped[str] = mapped_column(String(64), index=True)
    risk_level: Mapped[str] = mapped_column(String(8), index=True)
    operator_username: Mapped[str] = mapped_column(String(64), default="")
    operator_role: Mapped[str] = mapped_column(String(32), default="")
    arguments_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="success", index=True)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AuditLog(Base):
    """人工审批、写操作执行、驳回与紧急安全事件审计账本表。"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    action_type: Mapped[str] = mapped_column(String(64), index=True)
    risk_level: Mapped[str] = mapped_column(String(16), index=True)
    tool_name: Mapped[str] = mapped_column(String(64), default="")
    operator_username: Mapped[str] = mapped_column(String(64), default="")
    approver_username: Mapped[str] = mapped_column(String(64), default="")
    decision: Mapped[str] = mapped_column(String(32), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    idempotency_key: Mapped[str] = mapped_column(String(128), default="", index=True)
    target_ref: Mapped[str] = mapped_column(String(128), default="")
    arguments_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    execution_status: Mapped[str] = mapped_column(String(32), default="recorded")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SystemSetting(Base):
    """系统运行时可持久化配置表（LLM / BGE-M3 / BGE-Reranker 接口参数）。"""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
