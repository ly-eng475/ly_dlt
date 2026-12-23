"""园区智营罗盘多轮 AI 协同对话、SSE 事件流与 HITL L1/L2 审批恢复路由。"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit
from app.core.security import ROLE_LABELS, get_current_user, get_user_from_token
from app.db.models import ChatSession, User
from app.db.session import get_db
from app.services.event_bus import WorkflowEventBus

router = APIRouter(prefix="/api/v1", tags=["AI 协同对话与 HITL 审批"])


class SendChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = None


class HitlDecideRequest(BaseModel):
    action: Literal["approve", "modify", "reject"]
    modified_args: dict[str, Any] | None = None
    comment: str = ""


def _extract_interrupt(graph: Any, config: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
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


def _serialize_session(chat: ChatSession) -> dict[str, Any]:
    return {
        "id": chat.id,
        "thread_id": chat.thread_id,
        "username": chat.username,
        "user_role": chat.user_role,
        "user_role_label": ROLE_LABELS.get(chat.user_role, chat.user_role),
        "title": chat.title,
        "messages": chat.messages or [],
        "active_agents": chat.active_agents or [],
        "pipeline_stage": chat.pipeline_stage,
        "status": chat.status,
        "pending_hitl": chat.pending_hitl or {},
        "pending_risk_level": chat.pending_risk_level,
        "required_approver_role": chat.required_approver_role,
        "required_approver_role_label": ROLE_LABELS.get(chat.required_approver_role or "", "")
        if chat.required_approver_role
        else "",
        "trace_events": chat.trace_events or [],
        "created_at": chat.created_at.isoformat() if chat.created_at else "",
        "updated_at": chat.updated_at.isoformat() if chat.updated_at else "",
    }


def _sync_chat_from_graph(
    db: Session,
    chat: ChatSession,
    graph: Any,
    event_bus: WorkflowEventBus,
    *,
    append_assistant_reply: bool = True,
    notifier: Any | None = None,
) -> ChatSession:
    config = {"configurable": {"thread_id": chat.thread_id}}
    pending, values = _extract_interrupt(graph, config)

    chat.active_agents = list(values.get("active_agents") or chat.active_agents or [])
    chat.pipeline_stage = str(values.get("pipeline_stage") or chat.pipeline_stage)
    reply_text = str(values.get("assistant_reply") or "")

    if append_assistant_reply and reply_text:
        msgs = list(chat.messages or [])
        msgs.append(
            {
                "id": uuid.uuid4().hex[:10],
                "role": "assistant",
                "content": reply_text,
                "agents": chat.active_agents,
                "pipeline_stage": chat.pipeline_stage,
                "is_emergency": bool(values.get("is_emergency")),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        chat.messages = msgs

    if pending is not None:
        chat.status = "waiting_hitl"
        chat.pending_hitl = pending
        chat.pending_risk_level = str(pending.get("risk_level", "L1"))
        chat.required_approver_role = str(pending.get("required_approver_role", ""))
        db.commit()
        event_bus.emit(
            chat.thread_id,
            "hitl_interrupt",
            str(pending.get("agent", "HITLGate")),
            f"第 4 步 interrupt 存盘暂停：{pending.get('risk_label')} — {pending.get('action_label')}",
            {
                "risk_level": pending.get("risk_level"),
                "tool_name": pending.get("tool_name"),
                "modify_round": pending.get("modify_round", 0),
            },
        )
        if str(pending.get("risk_level")) == "L2" and notifier is not None:
            notifier.send_alert(
                title="🔴 园区智营罗盘 L2 审批待办提醒",
                content=(
                    f"- 审批动作：{pending.get('action_label')}（`{pending.get('tool_name')}`）\n"
                    f"- 发起人：{pending.get('initiator_display_name')}（{pending.get('initiator_username')}）\n"
                    f"- 会话线程：`{chat.thread_id}`\n"
                    f"- 请物业企服调度员或园区总经理尽快登录工作台审批处理。"
                ),
            )
    else:
        final_st = str(values.get("final_status") or "completed")
        chat.status = final_st
        chat.pending_hitl = {}
        chat.pending_risk_level = None
        chat.required_approver_role = None
        db.commit()

    db.refresh(chat)
    return chat


@router.post("/chat/send", status_code=status.HTTP_201_CREATED, summary="发送自然语言指令至园区智营罗盘 Supervisor")
def send_chat_message(
    payload: SendChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """接收用户自然语言需求，驱动五步 LangGraph 流水线（支持紧急红线、多轮 Redis 上下文与 L1/L2 存盘）。"""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    redis_client = getattr(getattr(request.app.state, "tool_context", None), "redis_client", None)
    enforce_rate_limit(
        redis_client,
        bucket_key=f"chat:{current_user.username}",
        limit=settings.rate_limit_chat_per_min,
        window_seconds=60,
        error_detail="对话请求过于频繁，请稍后再试",
    )
    thread_id = (payload.thread_id or "").strip() or f"ops-{uuid.uuid4().hex[:8]}"
    chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))

    if chat is None:
        chat = ChatSession(
            thread_id=thread_id,
            user_id=current_user.id,
            username=current_user.username,
            user_role=current_user.role,
            title=payload.message.strip()[:36],
            messages=[],
            active_agents=[],
            pipeline_stage="step1_supervisor",
            status="running",
            trace_events=[],
        )
        db.add(chat)
    else:
        if chat.status == "waiting_hitl":
            raise HTTPException(
                status_code=400,
                detail="当前会话存在待人工确认/审批的写操作，请先在下方卡片完成确认、修改或取消",
            )
        # 禁止受限租户续写他人会话
        if current_user.role == "tenant_user" and chat.username != current_user.username:
            raise HTTPException(status_code=403, detail="无权访问其他用户的协同会话")
        chat.status = "running"

    msgs = list(chat.messages or [])
    msgs.append(
        {
            "id": uuid.uuid4().hex[:10],
            "role": "user",
            "content": payload.message.strip(),
            "sender_name": current_user.display_name,
            "sender_role": current_user.role,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    chat.messages = msgs
    db.commit()
    db.refresh(chat)

    prior_history = [
        {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
        for m in (chat.messages or [])[:-1][-6:]
    ]
    graph = request.app.state.parkops_graph
    event_bus: WorkflowEventBus = request.app.state.event_bus
    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(
        {
            "thread_id": thread_id,
            "user_message": payload.message.strip(),
            "user_id": current_user.id,
            "username": current_user.username,
            "user_display_name": current_user.display_name,
            "user_role": current_user.role,
            "user_tenant_id": current_user.tenant_id,
            "conversation_history": prior_history,
        },
        config=config,
    )

    notifier = getattr(request.app.state, "notifier", None)
    chat = _sync_chat_from_graph(db, chat, graph, event_bus, append_assistant_reply=True, notifier=notifier)
    return _serialize_session(chat)


@router.post(
    "/chat/send/stream",
    summary="SSE 实时流式发送对话指令（边执行边推送轨迹、五步状态与答复增量）",
)
async def send_chat_message_stream(
    payload: SendChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """流式驱动五步 LangGraph 流水线，消除长思考模型的白屏等待感。"""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    redis_client = getattr(getattr(request.app.state, "tool_context", None), "redis_client", None)
    enforce_rate_limit(
        redis_client,
        bucket_key=f"chat:{current_user.username}",
        limit=settings.rate_limit_chat_per_min,
        window_seconds=60,
        error_detail="对话请求过于频繁，请稍后再试",
    )
    thread_id = (payload.thread_id or "").strip() or f"ops-{uuid.uuid4().hex[:8]}"
    chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
    if chat is None:
        chat = ChatSession(
            thread_id=thread_id,
            user_id=current_user.id,
            username=current_user.username,
            user_role=current_user.role,
            title=payload.message.strip()[:36],
            messages=[],
            active_agents=[],
            pipeline_stage="step1_supervisor",
            status="running",
            trace_events=[],
        )
        db.add(chat)
    else:
        if chat.status == "waiting_hitl":
            raise HTTPException(
                status_code=400,
                detail="当前会话存在待人工确认/审批的写操作，请先完成确认、修改或取消",
            )
        if current_user.role == "tenant_user" and chat.username != current_user.username:
            raise HTTPException(status_code=403, detail="无权访问其他用户的协同会话")
        chat.status = "running"

    prior_history = [
        {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
        for m in (chat.messages or [])[-6:]
    ]
    msgs = list(chat.messages or [])
    msgs.append(
        {
            "id": uuid.uuid4().hex[:10],
            "role": "user",
            "content": payload.message.strip(),
            "sender_name": current_user.display_name,
            "sender_role": current_user.role,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    chat.messages = msgs
    db.commit()
    db.refresh(chat)

    graph = request.app.state.parkops_graph
    event_bus: WorkflowEventBus = request.app.state.event_bus
    session_factory = request.app.state.session_factory
    user_snapshot = {
        "user_id": current_user.id,
        "username": current_user.username,
        "user_display_name": current_user.display_name,
        "user_role": current_user.role,
        "user_tenant_id": current_user.tenant_id,
    }
    clean_message = payload.message.strip()

    async def event_generator() -> AsyncIterator[str]:
        sub_q = event_bus.subscribe_local(thread_id)
        done_flag = threading.Event()
        worker_error: list[str] = []

        def _run_graph() -> None:
            try:
                graph.invoke(
                    {
                        "thread_id": thread_id,
                        "user_message": clean_message,
                        "conversation_history": prior_history,
                        **user_snapshot,
                    },
                    config={"configurable": {"thread_id": thread_id}},
                )
            except Exception as exc:
                worker_error.append(str(exc))
            finally:
                done_flag.set()

        yield f"event: session_init\ndata: {json.dumps({'thread_id': thread_id, 'pipeline_stage': 'step1_supervisor'}, ensure_ascii=False)}\n\n"

        worker = threading.Thread(target=_run_graph, daemon=True)
        worker.start()

        try:
            while not done_flag.is_set() or not sub_q.empty():
                try:
                    ev = sub_q.get_nowait()
                    yield f"event: trace\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    await asyncio.sleep(0.06)
        finally:
            event_bus.unsubscribe_local(thread_id, sub_q)

        if worker_error:
            yield f"event: error\ndata: {json.dumps({'detail': worker_error[0]}, ensure_ascii=False)}\n\n"
            return

        with session_factory() as sync_db:
            sync_chat = sync_db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
            if sync_chat is None:
                yield f"event: error\ndata: {json.dumps({'detail': '会话持久化异常'}, ensure_ascii=False)}\n\n"
                return
            sync_chat = _sync_chat_from_graph(
                sync_db,
                sync_chat,
                graph,
                event_bus,
                append_assistant_reply=True,
                notifier=getattr(request.app.state, "notifier", None),
            )
            serialized = _serialize_session(sync_chat)

        # 将最终答复平滑分块流式吐给前端渲染，增强响应观感
        reply_text = (
            serialized["messages"][-1]["content"]
            if serialized["messages"] and serialized["messages"][-1]["role"] == "assistant"
            else ""
        )
        chunk_size = 48
        for i in range(0, len(reply_text), chunk_size):
            piece = reply_text[i : i + chunk_size]
            yield f"event: delta\ndata: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.01)

        yield f"event: done\ndata: {json.dumps(serialized, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/sessions", summary="查询多轮协同会话列表（含角色隔离）")
def list_chat_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(ChatSession).order_by(ChatSession.updated_at.desc()).limit(30)
    rows = db.scalars(stmt).all()
    if current_user.role == "tenant_user":
        rows = [r for r in rows if r.username == current_user.username]
    return [_serialize_session(r) for r in rows]


@router.get("/chat/sessions/{thread_id}", summary="查询单个协同会话完整消息与执行轨迹")
def get_chat_session(
    thread_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
    if chat is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if current_user.role == "tenant_user" and chat.username != current_user.username:
        raise HTTPException(status_code=403, detail="无权查看其他用户会话")
    return _serialize_session(chat)


@router.get("/chat/sessions/{thread_id}/events", summary="SSE 实时订阅多 Agent 轨迹与工具调用事件流（强制 JWT 鉴权）")
async def stream_session_events(
    thread_id: str,
    request: Request,
    follow_seconds: float = Query(default=0.0, ge=0.0, le=30.0),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    auth_header = request.headers.get("authorization", "")
    raw_token = (
        auth_header[7:].strip()
        if auth_header.lower().startswith("bearer ")
        else (token or "").strip()
    )
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="订阅事件流需要提供身份认证令牌")
    settings = getattr(request.app.state, "settings", None) or get_settings()
    current_user = get_user_from_token(raw_token, settings, db)

    chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
    if chat is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if current_user.role == "tenant_user" and chat.username != current_user.username:
        raise HTTPException(status_code=403, detail="无权订阅其他用户的协同会话事件流")
    event_bus: WorkflowEventBus = request.app.state.event_bus
    return StreamingResponse(
        event_bus.stream_sse(thread_id, follow_seconds=follow_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/approvals/pending", summary="获取当前待处理 L1 / L2 HITL 审批队列")
def list_pending_approvals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ChatSession)
        .where(ChatSession.status == "waiting_hitl")
        .order_by(ChatSession.updated_at.desc())
    ).all()
    if current_user.role == "park_admin":
        return [_serialize_session(r) for r in rows]
    if current_user.role == "ops_dispatcher":
        return [
            _serialize_session(r)
            for r in rows
            if r.pending_risk_level == "L2" or r.username == current_user.username
        ]
    return [_serialize_session(r) for r in rows if r.username == current_user.username]


@router.post("/approvals/{thread_id}/decide", summary="提交 HITL 决策（确认/修改重检/驳回）并恢复 LangGraph")
def decide_hitl_approval(
    thread_id: str,
    payload: HitlDecideRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
    if chat is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if chat.status != "waiting_hitl" or not chat.pending_hitl:
        raise HTTPException(status_code=400, detail="当前会话未处于等待人工审批状态")

    pending = chat.pending_hitl
    risk = str(pending.get("risk_level", "L1"))
    allowed_roles = list(pending.get("required_approver_roles") or [])
    initiator = str(pending.get("initiator_username") or chat.username)

    if risk == "L1":
        if current_user.username != initiator and current_user.role != "park_admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"L1 本人确认写入仅限发起人（{initiator}）或园区总经理操作",
            )
    else:
        if current_user.role not in allowed_roles and current_user.role != "park_admin":
            needed = " / ".join(ROLE_LABELS.get(r, r) for r in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"L2 管理员审批写入需要【{needed}】权限",
            )

    graph = request.app.state.parkops_graph
    event_bus: WorkflowEventBus = request.app.state.event_bus
    config = {"configurable": {"thread_id": thread_id}}

    resume_data = {
        "action": payload.action,
        "modified_args": payload.modified_args or {},
        "comment": payload.comment,
        "approver_username": current_user.username,
        "approver_role": current_user.role,
    }
    graph.invoke(Command(resume=resume_data), config=config)

    # 修改回环产生新预览，确认或驳回产生最终答复
    notifier = getattr(request.app.state, "notifier", None)
    chat = _sync_chat_from_graph(db, chat, graph, event_bus, append_assistant_reply=True, notifier=notifier)
    return _serialize_session(chat)
