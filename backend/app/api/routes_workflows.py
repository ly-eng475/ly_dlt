"""LangGraph 多 Agent 工作流触发、SSE 实时轨迹流、方案书导出与 HITL 审批路由。"""

from __future__ import annotations

import uuid
from typing import Any, Literal
from urllib.parse import quote as url_quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ROLE_LABELS, get_current_user, require_roles
from app.db.models import Lead, User, WorkflowRun
from app.db.session import get_db
from app.services.event_bus import WorkflowEventBus

router = APIRouter(prefix="/api/v1", tags=["多 Agent 工作流与审批"])


class StartLeasingWorkflowRequest(BaseModel):
    lead_id: int
    unit_id: int | None = None
    proposed_rent_per_sqm: float | None = Field(default=None, gt=0)
    free_months: int = Field(default=1, ge=0, le=6)


class UpdateProposalRequest(BaseModel):
    proposal_markdown: str = Field(min_length=10)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str = ""
    adjusted_rent_per_sqm: float | None = Field(default=None, gt=0)
    adjusted_free_months: int | None = Field(default=None, ge=0, le=6)
    proposal_markdown: str | None = None


def _extract_interrupt(graph: Any, config: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """读取 LangGraph 检查点最新状态，提取挂起的 HITL interrupt 负载与已产出的业务结果。"""
    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {}) if snapshot else {}
    pending: dict[str, Any] | None = None
    if snapshot and snapshot.tasks:
        for task in snapshot.tasks:
            interrupts = getattr(task, "interrupts", None) or []
            if interrupts:
                val = getattr(interrupts[0], "value", None)
                if isinstance(val, dict):
                    pending = val
                    break
    return pending, values


def sync_workflow_run_from_graph(
    db: Session,
    run: WorkflowRun,
    graph: Any,
    event_bus: WorkflowEventBus,
) -> WorkflowRun:
    """将 LangGraph 断点状态与结果同步回 PostgreSQL WorkflowRun 表。"""
    config = {"configurable": {"thread_id": run.thread_id}}
    pending, values = _extract_interrupt(graph, config)

    run.current_node = str(values.get("current_node") or run.current_node)
    if values.get("proposal_markdown"):
        run.proposal_markdown = str(values["proposal_markdown"])

    # 保存核心结构化产物供前端展示
    result_keys = (
        "lead",
        "unit_candidates",
        "selected_unit",
        "matched_policies",
        "subsidy_estimate",
        "quote",
        "compliance_result",
        "compliance_summary",
        "onboarding_draft",
        "onboarding_workorders",
        "created_tenant_id",
        "tenant_profile",
        "renewal_workorder",
        "alert_id",
    )
    run.result_payload = {k: values[k] for k in result_keys if k in values}

    if pending is not None:
        prev_gate = run.pending_gate
        run.status = "waiting_approval"
        run.pending_gate = str(pending.get("gate", ""))
        run.required_role = str(pending.get("required_role", ""))
        run.pending_payload = pending
        db.commit()
        if prev_gate != run.pending_gate:
            event_bus.emit(
                run.thread_id,
                "hitl_interrupt",
                "ComplianceReview" if run.pending_gate in ("discount_approval", "renewal_approval") else (
                    "LeasingAdvisor" if run.pending_gate == "proposal_confirm" else "TenantOps"
                ),
                f"工作流已暂停，等待【{ROLE_LABELS.get(run.required_role or '', run.required_role or '')}】审批：{pending.get('gate_label', run.pending_gate)}",
                pending,
            )
    else:
        final_status = str(values.get("final_status") or "completed")
        run.status = final_status
        run.pending_gate = None
        run.required_role = None
        run.pending_payload = {}
        db.commit()

    db.refresh(run)
    return run


def serialize_workflow_run(run: WorkflowRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "thread_id": run.thread_id,
        "workflow_type": run.workflow_type,
        "target_id": run.target_id,
        "status": run.status,
        "current_node": run.current_node,
        "pending_gate": run.pending_gate,
        "required_role": run.required_role,
        "required_role_label": ROLE_LABELS.get(run.required_role or "", "") if run.required_role else "",
        "pending_payload": run.pending_payload or {},
        "result_payload": run.result_payload or {},
        "proposal_markdown": run.proposal_markdown or "",
        "trace_events": run.trace_events or [],
        "created_by": run.created_by,
        "created_at": run.created_at.isoformat() if run.created_at else "",
        "updated_at": run.updated_at.isoformat() if run.updated_at else "",
    }


def _resolve_graph(request: Request, workflow_type: str) -> Any:
    if workflow_type == "leasing":
        return request.app.state.leasing_graph
    if workflow_type == "renewal":
        return getattr(request.app.state, "renewal_graph", None)
    return None


@router.post(
    "/workflows/leasing/start",
    status_code=status.HTTP_201_CREATED,
    summary="启动 LangGraph 三 Agent 招商方案工作流",
)
def start_leasing_workflow(
    payload: StartLeasingWorkflowRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "leasing_manager")),
) -> dict[str, Any]:
    lead = db.get(Lead, payload.lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="招商线索不存在")

    thread_id = f"lease-{payload.lead_id}-{uuid.uuid4().hex[:8]}"
    run = WorkflowRun(
        thread_id=thread_id,
        workflow_type="leasing",
        target_id=payload.lead_id,
        status="running",
        current_node="leasing_advisor",
        created_by=current_user.display_name,
        trace_events=[],
    )
    lead.status = "analyzing"
    db.add(run)
    db.commit()
    db.refresh(run)

    graph = request.app.state.leasing_graph
    event_bus: WorkflowEventBus = request.app.state.event_bus
    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "thread_id": thread_id,
        "lead_id": payload.lead_id,
        "requested_unit_id": payload.unit_id,
        "requested_rent_per_sqm": payload.proposed_rent_per_sqm,
        "requested_free_months": payload.free_months,
        "revision_count": 0,
        "excluded_policy_codes": [],
    }
    try:
        graph.invoke(initial_state, config=config)
    except Exception as exc:
        run.status = "failed"
        db.commit()
        raise HTTPException(status_code=500, detail=f"招商工作流执行异常：{exc}") from exc

    run = sync_workflow_run_from_graph(db, run, graph, event_bus)
    lead = db.get(Lead, payload.lead_id)
    if lead is not None and run.status == "waiting_approval":
        lead.status = "pending_approval" if run.pending_gate == "discount_approval" else "proposal_ready"
        db.commit()
    return serialize_workflow_run(run)


@router.get("/workflows", summary="查询多 Agent 工作流运行历史")
def list_workflows(
    workflow_type: str | None = Query(default=None),
    target_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(WorkflowRun).order_by(WorkflowRun.id.desc())
    if workflow_type:
        stmt = stmt.where(WorkflowRun.workflow_type == workflow_type)
    if target_id is not None:
        stmt = stmt.where(WorkflowRun.target_id == target_id)
    return [serialize_workflow_run(r) for r in db.scalars(stmt).all()]


@router.get("/workflows/{thread_id}", summary="查询单个工作流实例与完整轨迹")
def get_workflow(thread_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
    if run is None:
        raise HTTPException(status_code=404, detail="工作流记录不存在")
    return serialize_workflow_run(run)


@router.get("/workflows/{thread_id}/events", summary="SSE 订阅多 Agent 执行与 MCP 调用事件流")
async def stream_workflow_events(
    thread_id: str,
    request: Request,
    follow_seconds: float = Query(default=0.0, ge=0.0, le=30.0),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
    if run is None:
        raise HTTPException(status_code=404, detail="工作流记录不存在")
    event_bus: WorkflowEventBus = request.app.state.event_bus
    return StreamingResponse(
        event_bus.stream_sse(thread_id, follow_seconds=follow_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.patch("/workflows/{thread_id}/proposal", summary="在线保存编辑后的《定制招商入驻方案书》")
def update_workflow_proposal(
    thread_id: str,
    payload: UpdateProposalRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "leasing_manager", "approval_director")),
) -> dict[str, Any]:
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
    if run is None:
        raise HTTPException(status_code=404, detail="工作流记录不存在")
    run.proposal_markdown = payload.proposal_markdown
    db.commit()
    db.refresh(run)
    return serialize_workflow_run(run)


@router.get("/workflows/{thread_id}/proposal/export", summary="导出 Markdown 格式方案书文件")
def export_workflow_proposal(thread_id: str, db: Session = Depends(get_db)) -> Response:
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
    if run is None:
        raise HTTPException(status_code=404, detail="工作流记录不存在")
    company = (
        (run.result_payload or {}).get("lead", {}).get("company_name")
        or (run.result_payload or {}).get("tenant_profile", {}).get("company_name")
        or thread_id
    )
    filename = f"星河智谷_定制方案书_{company}.md"
    encoded = url_quote(filename)
    return Response(
        content=(run.proposal_markdown or "").encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.get("/approvals/pending", summary="获取待人工审批的 HITL 卡点列表")
def list_pending_approvals(
    role: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = (
        select(WorkflowRun)
        .where(WorkflowRun.status == "waiting_approval")
        .order_by(WorkflowRun.updated_at.desc())
    )
    runs = db.scalars(stmt).all()
    if role and role != "admin":
        runs = [r for r in runs if r.required_role == role]
    return [serialize_workflow_run(r) for r in runs]


@router.post("/approvals/{thread_id}/decide", summary="提交 HITL 审批决定并恢复 LangGraph 状态机")
def decide_approval(
    thread_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
    if run is None:
        raise HTTPException(status_code=404, detail="工作流记录不存在")
    if run.status != "waiting_approval" or not run.pending_gate:
        raise HTTPException(status_code=400, detail="当前工作流未处于等待审批状态")

    required_role = run.required_role or "admin"
    if current_user.role != "admin" and current_user.role != required_role:
        needed = ROLE_LABELS.get(required_role, required_role)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"当前审批卡点需要【{needed}】或【园区管理员】角色操作",
        )

    graph = _resolve_graph(request, run.workflow_type)
    if graph is None:
        raise HTTPException(status_code=500, detail=f"未加载工作流引擎：{run.workflow_type}")

    resume_payload: dict[str, Any] = {
        "decision": payload.decision,
        "comment": payload.comment,
        "approver": current_user.display_name,
        "approver_role": current_user.role,
    }
    if payload.adjusted_rent_per_sqm is not None:
        resume_payload["adjusted_rent_per_sqm"] = payload.adjusted_rent_per_sqm
    if payload.adjusted_free_months is not None:
        resume_payload["adjusted_free_months"] = payload.adjusted_free_months
    if payload.proposal_markdown is not None:
        resume_payload["proposal_markdown"] = payload.proposal_markdown
    elif run.pending_gate == "proposal_confirm" and run.proposal_markdown:
        resume_payload["proposal_markdown"] = run.proposal_markdown

    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(Command(resume=resume_payload), config=config)

    event_bus: WorkflowEventBus = request.app.state.event_bus
    run = sync_workflow_run_from_graph(db, run, graph, event_bus)

    # 同步招商线索状态
    if run.workflow_type == "leasing":
        lead = db.get(Lead, run.target_id)
        if lead is not None:
            if run.status == "rejected":
                lead.status = "closed"
            elif run.status == "waiting_approval":
                lead.status = (
                    "pending_approval"
                    if run.pending_gate == "discount_approval"
                    else "proposal_ready"
                )
            elif run.status == "completed":
                lead.status = "contracted"
            db.commit()

    return serialize_workflow_run(run)
