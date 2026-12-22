"""入驻交付看板工单、日常企服智能分诊与在园租户巡检预警路由。"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.routes_workflows import serialize_workflow_run, sync_workflow_run_from_graph
from app.core.security import get_current_user, require_roles
from app.db.models import Tenant, TenantAlert, Unit, User, WorkOrder, WorkflowRun
from app.db.session import get_db
from app.mcp_server.tools import ParkToolContext, tool_dispatch_service_ticket, tool_scan_tenant_alerts
from app.services.event_bus import WorkflowEventBus

router = APIRouter(prefix="/api/v1", tags=["交付看板与在园企服"])


class WorkOrderUpdate(BaseModel):
    status: Literal["todo", "in_progress", "blocked", "done"] | None = None
    priority: Literal["high", "medium", "low"] | None = None
    assignee_name: str | None = None
    sop_summary: str | None = None


class DispatchTicketRequest(BaseModel):
    tenant_id: int
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2)


class AlertScanRequest(BaseModel):
    expiring_days_threshold: int = Field(default=90, ge=7, le=365)


class AlertUpdateRequest(BaseModel):
    status: Literal["open", "in_review", "resolved", "dismissed"]


class GenerateRenewalRequest(BaseModel):
    proposed_discount_pct: float = Field(default=5.0, ge=0.0, le=30.0)
    proposed_free_months: int = Field(default=2, ge=0, le=6)


def _serialize_workorder(order: WorkOrder, tenant_names: dict[int, str]) -> dict[str, Any]:
    return {
        "id": order.id,
        "order_no": order.order_no,
        "order_type": order.order_type,
        "category": order.category,
        "department": order.department,
        "title": order.title,
        "description": order.description,
        "priority": order.priority,
        "status": order.status,
        "sla_hours": order.sla_hours,
        "due_at": order.due_at.isoformat() if order.due_at else "",
        "depends_on_order_no": order.depends_on_order_no,
        "lead_id": order.lead_id,
        "tenant_id": order.tenant_id,
        "company_name": tenant_names.get(order.tenant_id or -1, ""),
        "assignee_name": order.assignee_name,
        "sop_summary": order.sop_summary,
        "created_at": order.created_at.isoformat() if order.created_at else "",
        "updated_at": order.updated_at.isoformat() if order.updated_at else "",
    }


def _serialize_alert(alert: TenantAlert) -> dict[str, Any]:
    tenant = alert.tenant
    unit = tenant.unit if tenant else None
    return {
        "id": alert.id,
        "tenant_id": alert.tenant_id,
        "company_name": tenant.company_name if tenant else "",
        "unit_code": unit.unit_code if unit else "",
        "alert_type": alert.alert_type,
        "severity": alert.severity,
        "title": alert.title,
        "summary": alert.summary,
        "recommended_action": alert.recommended_action,
        "status": alert.status,
        "workflow_thread_id": alert.workflow_thread_id,
        "created_at": alert.created_at.isoformat() if alert.created_at else "",
        "updated_at": alert.updated_at.isoformat() if alert.updated_at else "",
    }


# ==================== 工单与入驻交付看板 ====================


@router.get("/workorders", summary="查询跨部门入驻交付工单与日常企服工单")
def list_workorders(
    order_type: str | None = Query(default=None),
    order_status: str | None = Query(default=None, alias="status"),
    department: str | None = Query(default=None),
    tenant_id: int | None = Query(default=None),
    lead_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(WorkOrder).order_by(WorkOrder.id.desc())
    if order_type:
        stmt = stmt.where(WorkOrder.order_type == order_type)
    if order_status:
        stmt = stmt.where(WorkOrder.status == order_status)
    if department:
        stmt = stmt.where(WorkOrder.department == department)
    if tenant_id is not None:
        stmt = stmt.where(WorkOrder.tenant_id == tenant_id)
    if lead_id is not None:
        stmt = stmt.where(WorkOrder.lead_id == lead_id)

    orders = db.scalars(stmt).all()
    tenants = db.scalars(select(Tenant)).all()
    tenant_names = {t.id: t.company_name for t in tenants}
    return [_serialize_workorder(o, tenant_names) for o in orders]


@router.patch("/workorders/{order_id}", summary="更新工单看板状态、负责人或处置记录")
def update_workorder(
    order_id: int,
    payload: WorkOrderUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "service_specialist", "leasing_manager", "approval_director")),
) -> dict[str, Any]:
    order = db.get(WorkOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="工单不存在")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(order, field, value)
    db.commit()
    db.refresh(order)
    tenants = db.scalars(select(Tenant)).all()
    tenant_names = {t.id: t.company_name for t in tenants}
    return _serialize_workorder(order, tenant_names)


@router.post(
    "/tickets/dispatch",
    status_code=status.HTTP_201_CREATED,
    summary="企服运营 Agent 智能分诊并派发日常企服工单",
)
def dispatch_service_ticket_api(
    payload: DispatchTicketRequest,
    request: Request,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    ctx: ParkToolContext = request.app.state.tool_context
    result = tool_dispatch_service_ticket(
        ctx,
        tenant_id=payload.tenant_id,
        title=payload.title,
        description=payload.description,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "派单失败"))
    return result


# ==================== 租户巡检预警与续租审批 ====================


@router.get("/alerts", summary="查询在园租户预警中心列表")
def list_alerts(
    alert_status: str | None = Query(default=None, alias="status"),
    alert_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = (
        select(TenantAlert)
        .options(selectinload(TenantAlert.tenant).selectinload(Tenant.unit))
        .order_by(TenantAlert.id.desc())
    )
    if alert_status:
        stmt = stmt.where(TenantAlert.status == alert_status)
    if alert_type:
        stmt = stmt.where(TenantAlert.alert_type == alert_type)
    return [_serialize_alert(a) for a in db.scalars(stmt).all()]


@router.post("/alerts/scan", summary="触发企服运营 Agent 立即执行在园租户全量巡检")
def scan_alerts_now(
    payload: AlertScanRequest | None = None,
    request: Request = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "service_specialist", "leasing_manager", "approval_director")),
) -> dict[str, Any]:
    threshold = payload.expiring_days_threshold if payload else 90
    ctx: ParkToolContext = request.app.state.tool_context
    scan_summary = tool_scan_tenant_alerts(ctx, expiring_days_threshold=threshold)
    stmt = (
        select(TenantAlert)
        .options(selectinload(TenantAlert.tenant).selectinload(Tenant.unit))
        .order_by(TenantAlert.id.desc())
    )
    alerts = [_serialize_alert(a) for a in db.scalars(stmt).all()]
    return {"scan_summary": scan_summary, "alerts": alerts}


@router.patch("/alerts/{alert_id}", summary="更新预警处理状态")
def update_alert_status(
    alert_id: int,
    payload: AlertUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "service_specialist", "approval_director")),
) -> dict[str, Any]:
    stmt = (
        select(TenantAlert)
        .options(selectinload(TenantAlert.tenant).selectinload(Tenant.unit))
        .where(TenantAlert.id == alert_id)
    )
    alert = db.scalar(stmt)
    if alert is None:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    alert.status = payload.status
    db.commit()
    db.refresh(alert)
    return _serialize_alert(alert)


@router.post(
    "/alerts/{alert_id}/generate-renewal",
    status_code=status.HTTP_201_CREATED,
    summary="为临期/扩租预警发起续约优惠多 Agent 审批流（HITL 卡点 4）",
)
def generate_renewal_workflow(
    alert_id: int,
    payload: GenerateRenewalRequest | None = None,
    request: Request = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "service_specialist", "leasing_manager")),
) -> dict[str, Any]:
    alert = db.get(TenantAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="预警记录不存在")

    req = payload or GenerateRenewalRequest()
    thread_id = f"renew-{alert.tenant_id}-{uuid.uuid4().hex[:8]}"
    run = WorkflowRun(
        thread_id=thread_id,
        workflow_type="renewal",
        target_id=alert.tenant_id,
        status="running",
        current_node="tenant_ops_prepare",
        created_by=current_user.display_name,
        trace_events=[],
    )
    alert.status = "in_review"
    alert.workflow_thread_id = thread_id
    db.add(run)
    db.commit()
    db.refresh(run)

    graph = request.app.state.renewal_graph
    event_bus: WorkflowEventBus = request.app.state.event_bus
    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(
        {
            "thread_id": thread_id,
            "alert_id": alert.id,
            "tenant_id": alert.tenant_id,
            "proposed_discount_pct": req.proposed_discount_pct,
            "proposed_free_months": req.proposed_free_months,
        },
        config=config,
    )
    run = sync_workflow_run_from_graph(db, run, graph, event_bus)
    return serialize_workflow_run(run)
