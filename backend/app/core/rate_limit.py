"""基于 Redis（不可用时自动平滑回退本地内存）的轻量接口限流器。"""

from __future__ import annotations

import time
from threading import Lock
from typing import Any

from fastapi import HTTPException, status

_LOCAL_LOCK = Lock()
_LOCAL_BUCKETS: dict[str, tuple[int, float]] = {}


def enforce_rate_limit(
    redis_client: Any | None,
    *,
    bucket_key: str,
    limit: int,
    window_seconds: int = 60,
    error_detail: str = "请求过于频繁，请稍后再试",
) -> None:
    """在指定时间窗口内校验请求次数，超限时抛出 HTTP 429。"""
    if limit <= 0:
        return

    full_key = f"parkops:rl:{bucket_key}"
    if redis_client is not None:
        try:
            count = int(redis_client.incr(full_key))
            if count == 1:
                redis_client.expire(full_key, window_seconds)
            if count > limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=error_detail,
                )
            return
        except HTTPException:
            raise
        except Exception:
            # Redis 瞬时不可用时回退本地内存计数，不中断核心业务
            pass

    now = time.monotonic()
    with _LOCAL_LOCK:
        prev = _LOCAL_BUCKETS.get(full_key)
        if prev is None or now >= prev[1]:
            _LOCAL_BUCKETS[full_key] = (1, now + window_seconds)
            return
        new_count = prev[0] + 1
        _LOCAL_BUCKETS[full_key] = (new_count, prev[1])
        if new_count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=error_detail,
            )


def reset_local_rate_limits() -> None:
    """供测试清理本地内存限流状态。"""
    with _LOCAL_LOCK:
        _LOCAL_BUCKETS.clear()
