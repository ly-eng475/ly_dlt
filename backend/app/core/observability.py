"""企业级结构化 JSON 日志、X-Request-ID 追踪中间件与统一异常处理。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("parkops.access")


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        return json.dumps(payload, ensure_ascii=False)


def configure_structured_logging() -> None:
    """配置面向生产容器 stdout 采集的结构化 JSON 访问日志。"""
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JsonLogFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False


def install_observability(app: FastAPI) -> None:
    """为 FastAPI 应用安装 X-Request-ID 追踪中间件与统一异常兜底处理器。"""
    configure_structured_logging()

    @app.middleware("http")
    async def _request_id_and_access_log(request: Request, call_next: Any) -> Any:
        request_id = (request.headers.get("x-request-id") or "").strip() or f"req-{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            logger.error(
                "unhandled_exception",
                extra={
                    "extra_fields": {
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "latency_ms": elapsed_ms,
                        "error": str(exc),
                    }
                },
            )
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "服务内部处理异常，请凭请求编号联系系统管理员排查",
                    "request_id": request_id,
                },
                headers={"X-Request-ID": request_id},
            )

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "http_access",
            extra={
                "extra_fields": {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "latency_ms": elapsed_ms,
                }
            },
        )
        return response
