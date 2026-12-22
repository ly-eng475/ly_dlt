"""基于 Redis Pub/Sub 与 PostgreSQL 轨迹持久化的多 Agent 实时事件总线。"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

import redis
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import WorkflowRun

logger = logging.getLogger(__name__)


class WorkflowEventBus:
    """记录多 Agent 执行节点与 MCP 工具调用轨迹，并通过 Redis Pub/Sub 推送 SSE 事件流。"""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        redis_url: str | None = None,
        enable_redis: bool = True,
    ) -> None:
        self.session_factory = session_factory
        self.redis_url = redis_url
        self.enable_redis = enable_redis and bool(redis_url)
        self._sync_redis: redis.Redis | None = None
        if self.enable_redis and redis_url:
            try:
                self._sync_redis = redis.Redis.from_url(
                    redis_url,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
            except Exception:
                self._sync_redis = None

    @staticmethod
    def channel_name(thread_id: str) -> str:
        return f"park:workflow:{thread_id}"

    def emit(
        self,
        thread_id: str,
        event_type: str,
        agent: str,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """持久化一条轨迹事件并广播至 Redis Pub/Sub。"""
        event = {
            "id": uuid.uuid4().hex[:12],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "thread_id": thread_id,
            "event_type": event_type,
            "agent": agent,
            "summary": summary,
            "payload": payload or {},
        }

        with self.session_factory() as db:
            run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
            if run is not None:
                history = list(run.trace_events or [])
                history.append(event)
                run.trace_events = history
                db.commit()

        if self._sync_redis is not None:
            try:
                self._sync_redis.publish(
                    self.channel_name(thread_id),
                    json.dumps(event, ensure_ascii=False),
                )
            except Exception as exc:
                logger.debug("Redis 事件发布降级忽略: %s", exc)

        return event

    async def stream_sse(self, thread_id: str, follow_seconds: float = 0.0) -> AsyncIterator[str]:
        """先回放数据库历史轨迹，必要时订阅 Redis 实时推送。"""
        with self.session_factory() as db:
            run = db.scalar(select(WorkflowRun).where(WorkflowRun.thread_id == thread_id))
            history = list(run.trace_events or []) if run is not None else []
            status_val = run.status if run is not None else "unknown"

        for event in history:
            yield f"event: {event['event_type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

        # 当工作流处于终态或等待人工审批（静默挂起）或无需长轮询时，返回 snapshot_end 便于前端平滑收尾
        if status_val in ("completed", "rejected", "failed", "waiting_approval") or follow_seconds <= 0:
            end_payload = {"thread_id": thread_id, "status": status_val}
            yield f"event: stream_end\ndata: {json.dumps(end_payload, ensure_ascii=False)}\n\n"
            return

        if not (self.enable_redis and self.redis_url):
            end_payload = {"thread_id": thread_id, "status": status_val}
            yield f"event: stream_end\ndata: {json.dumps(end_payload, ensure_ascii=False)}\n\n"
            return

        client = aioredis.from_url(self.redis_url)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(self.channel_name(thread_id))
            deadline = asyncio.get_running_loop().time() + follow_seconds
            while asyncio.get_running_loop().time() < deadline:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
                if msg and msg.get("data"):
                    raw = msg["data"]
                    text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                    parsed = json.loads(text)
                    yield f"event: {parsed.get('event_type', 'update')}\ndata: {text}\n\n"
                    if parsed.get("event_type") in ("workflow_completed", "hitl_interrupt"):
                        break
        except Exception as exc:
            logger.debug("SSE Redis 订阅结束: %s", exc)
        finally:
            try:
                await pubsub.unsubscribe(self.channel_name(thread_id))
                await pubsub.close()
                await client.aclose()
            except Exception:
                pass
            yield f"event: stream_end\ndata: {json.dumps({'thread_id': thread_id}, ensure_ascii=False)}\n\n"

    def close(self) -> None:
        if self._sync_redis is not None:
            try:
                self._sync_redis.close()
            except Exception:
                pass
