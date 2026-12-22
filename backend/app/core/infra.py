"""PostgreSQL、Redis 与 Milvus 基础设施健康探针。"""

from __future__ import annotations

import asyncio
import socket
import time
from datetime import datetime, timezone
from typing import Literal

import httpx
import psycopg
import redis
from pydantic import BaseModel

from app.core.config import Settings

HealthState = Literal["healthy", "degraded", "unavailable"]


class ServiceHealth(BaseModel):
    """单个基础设施组件的健康检查结果。"""

    name: str
    status: HealthState
    latency_ms: float
    detail: str


class InfraHealthResponse(BaseModel):
    """基础设施整体连通性响应。"""

    status: Literal["healthy", "degraded"]
    checked_at: str
    services: dict[str, ServiceHealth]


def check_postgres(settings: Settings, timeout_seconds: float = 2.0) -> ServiceHealth:
    """探测 PostgreSQL 连通性并执行轻量 SELECT 1。"""
    start = time.perf_counter()
    connect_timeout = max(1, int(round(timeout_seconds)))
    try:
        with psycopg.connect(settings.psycopg_dsn, connect_timeout=connect_timeout) as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return ServiceHealth(
            name="PostgreSQL",
            status="healthy",
            latency_ms=latency_ms,
            detail=f"{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db} 连接正常",
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return ServiceHealth(
            name="PostgreSQL",
            status="unavailable",
            latency_ms=latency_ms,
            detail=f"连接失败：{exc.__class__.__name__}",
        )


def check_redis(settings: Settings, timeout_seconds: float = 2.0) -> ServiceHealth:
    """探测 Redis 连通性并执行 PING。"""
    start = time.perf_counter()
    client: redis.Redis | None = None
    try:
        client = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=timeout_seconds,
            socket_timeout=timeout_seconds,
        )
        ok = bool(client.ping())
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        if ok:
            return ServiceHealth(
                name="Redis",
                status="healthy",
                latency_ms=latency_ms,
                detail=f"{settings.redis_host}:{settings.redis_port} PING 正常",
            )
        return ServiceHealth(
            name="Redis",
            status="degraded",
            latency_ms=latency_ms,
            detail="PING 返回异常响应",
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return ServiceHealth(
            name="Redis",
            status="unavailable",
            latency_ms=latency_ms,
            detail=f"连接失败：{exc.__class__.__name__}",
        )
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def check_milvus(settings: Settings, timeout_seconds: float = 2.0) -> ServiceHealth:
    """探测 Milvus 19530 gRPC 端口可达性与 9091 /healthz 就绪状态。"""
    start = time.perf_counter()
    try:
        with socket.create_connection(
            (settings.milvus_host, settings.milvus_port),
            timeout=timeout_seconds,
        ):
            pass

        health_url = f"http://{settings.milvus_host}:{settings.milvus_health_port}/healthz"
        response = httpx.get(health_url, timeout=timeout_seconds)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        if response.status_code == 200 and "ok" in response.text.lower():
            return ServiceHealth(
                name="Milvus",
                status="healthy",
                latency_ms=latency_ms,
                detail=f"{settings.milvus_host}:{settings.milvus_port} 向量服务就绪",
            )
        return ServiceHealth(
            name="Milvus",
            status="degraded",
            latency_ms=latency_ms,
            detail=f"健康接口返回 HTTP {response.status_code}",
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return ServiceHealth(
            name="Milvus",
            status="unavailable",
            latency_ms=latency_ms,
            detail=f"连接失败：{exc.__class__.__name__}",
        )


async def check_all_infra(
    settings: Settings,
    timeout_seconds: float = 2.0,
) -> InfraHealthResponse:
    """并发探测 PostgreSQL、Redis 与 Milvus 三项核心基础设施。"""
    pg_health, redis_health, milvus_health = await asyncio.gather(
        asyncio.to_thread(check_postgres, settings, timeout_seconds),
        asyncio.to_thread(check_redis, settings, timeout_seconds),
        asyncio.to_thread(check_milvus, settings, timeout_seconds),
    )
    services = {
        "postgres": pg_health,
        "redis": redis_health,
        "milvus": milvus_health,
    }
    overall: Literal["healthy", "degraded"] = (
        "healthy" if all(item.status == "healthy" for item in services.values()) else "degraded"
    )
    return InfraHealthResponse(
        status=overall,
        checked_at=datetime.now(timezone.utc).isoformat(),
        services=services,
    )
