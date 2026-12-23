"""基于 Redis Pub/Sub、Redis 多轮会话缓存与 PostgreSQL 轨迹持久化的事件总线。"""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from threading import Lock
from typing import Any

import redis
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ChatSession

logger = logging.getLogger(__name__)


class WorkflowEventBus:
    """持久化 Agent/MCP 轨迹事件至 ChatSession，同时通过 Redis 管理多轮会话上下文与 SSE 广播。"""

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
        self._local_session_cache: dict[str, dict[str, Any]] = {}
        self._sub_lock = Lock()
        self._local_subscribers: dict[str, list[queue.Queue[dict[str, Any]]]] = {}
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
        return f"parkops:session:{thread_id}"

    @staticmethod
    def context_key(thread_id: str) -> str:
        return f"parkops:ctx:{thread_id}"

    def save_session_context(self, thread_id: str, ctx_data: dict[str, Any]) -> None:
        """将多轮会话上下文写入 Redis（TTL 6 小时），Redis 不可达时写入进程缓存。"""
        self._local_session_cache[thread_id] = dict(ctx_data)
        if self._sync_redis is not None:
            try:
                self._sync_redis.set(
                    self.context_key(thread_id),
                    json.dumps(ctx_data, ensure_ascii=False),
                    ex=21600,
                )
            except Exception as exc:
                logger.debug("Redis 会话上下文写入降级: %s", exc)

    def load_session_context(self, thread_id: str) -> dict[str, Any]:
        """从 Redis 读取多轮会话状态（如上轮提及的企业、房源与工单编号）。"""
        if self._sync_redis is not None:
            try:
                raw = self._sync_redis.get(self.context_key(thread_id))
                if raw:
                    text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                    return json.loads(text)
            except Exception:
                pass
        return dict(self._local_session_cache.get(thread_id, {}))

    def subscribe_local(self, thread_id: str) -> queue.Queue[dict[str, Any]]:
        """注册进程内实时轨迹订阅队列（供 POST /chat/send/stream 流式推送使用）。"""
        q: queue.Queue[dict[str, Any]] = queue.Queue()
        with self._sub_lock:
            self._local_subscribers.setdefault(thread_id, []).append(q)
        return q

    def unsubscribe_local(self, thread_id: str, q: queue.Queue[dict[str, Any]]) -> None:
        with self._sub_lock:
            subs = self._local_subscribers.get(thread_id)
            if subs and q in subs:
                subs.remove(q)
            if subs is not None and not subs:
                self._local_subscribers.pop(thread_id, None)

    def emit(
        self,
        thread_id: str,
        event_type: str,
        agent: str,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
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
            chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
            if chat is not None:
                history = list(chat.trace_events or [])
                history.append(event)
                chat.trace_events = history[-120:]
                db.commit()

        with self._sub_lock:
            for q in list(self._local_subscribers.get(thread_id, [])):
                try:
                    q.put_nowait(event)
                except Exception:
                    pass

        if self._sync_redis is not None:
            try:
                self._sync_redis.publish(
                    self.channel_name(thread_id),
                    json.dumps(event, ensure_ascii=False),
                )
            except Exception:
                pass
        return event

    async def stream_sse(self, thread_id: str, follow_seconds: float = 0.0) -> AsyncIterator[str]:
        with self.session_factory() as db:
            chat = db.scalar(select(ChatSession).where(ChatSession.thread_id == thread_id))
            history = list(chat.trace_events or []) if chat is not None else []
            status_val = chat.status if chat is not None else "unknown"

        for event in history:
            yield f"event: {event['event_type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

        if status_val in ("completed", "waiting_hitl", "rejected", "emergency", "active") or follow_seconds <= 0:
            yield f"event: stream_end\ndata: {json.dumps({'thread_id': thread_id, 'status': status_val}, ensure_ascii=False)}\n\n"
            return

        if not (self.enable_redis and self.redis_url):
            yield f"event: stream_end\ndata: {json.dumps({'thread_id': thread_id, 'status': status_val}, ensure_ascii=False)}\n\n"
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
                    if parsed.get("event_type") in ("turn_completed", "hitl_interrupt"):
                        break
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
