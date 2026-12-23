"""15 个 FastMCP 业务工具元数据目录与调用指标注册表。"""

from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Any

from app.mcp_server.security_gate import TOOL_POLICIES


class MCPToolRegistry:
    """线程安全的 15 个标准 MCP 工具目录与实时延迟/调用计数器。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self._stats: dict[str, dict[str, Any]] = {
            name: {"call_count": 0, "total_latency_ms": 0.0, "last_called_at": None}
            for name in TOOL_POLICIES
        }

    def record_call(self, tool_name: str, latency_ms: float) -> None:
        with self._lock:
            stat = self._stats.setdefault(
                tool_name,
                {"call_count": 0, "total_latency_ms": 0.0, "last_called_at": None},
            )
            stat["call_count"] += 1
            stat["total_latency_ms"] += latency_ms
            stat["last_called_at"] = datetime.now(timezone.utc).isoformat()

    def list_tools(self) -> list[dict[str, Any]]:
        with self._lock:
            items: list[dict[str, Any]] = []
            for name, spec in TOOL_POLICIES.items():
                stat = self._stats.get(name, {})
                calls = int(stat.get("call_count", 0))
                total_ms = float(stat.get("total_latency_ms", 0.0))
                schema = spec.input_model.model_json_schema()
                props = schema.get("properties", {})
                items.append(
                    {
                        "name": spec.name,
                        "agent": spec.agent,
                        "domain": spec.domain,
                        "risk_level": spec.risk_level,
                        "requires_hitl": spec.requires_hitl,
                        "allowed_caller_roles": list(spec.allowed_caller_roles),
                        "description": spec.description,
                        "parameters": {
                            k: f"{v.get('type', 'any')} {'(必填)' if k in (schema.get('required') or []) else '(可选)'}"
                            for k, v in props.items()
                        },
                        "call_count": calls,
                        "avg_latency_ms": round(total_ms / calls, 2) if calls else 0.0,
                        "last_called_at": stat.get("last_called_at"),
                    }
                )
            return items
