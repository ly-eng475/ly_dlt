"""MCP 工具中心目录查询与在线调试调用路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.db.models import User
from app.mcp_server.tools import ParkToolContext, invoke_tool

router = APIRouter(prefix="/api/v1/mcp", tags=["MCP 工具中心"])


class McpInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.get("/tools", summary="获取全部已注册标准 MCP 工具与调用统计")
def list_mcp_tools(request: Request) -> dict[str, Any]:
    ctx: ParkToolContext = request.app.state.tool_context
    tools = ctx.registry.list_tools()
    return {
        "endpoint": "/mcp",
        "transport": "Streamable HTTP (FastMCP)",
        "total_tools": len(tools),
        "tools": tools,
    }


@router.post("/tools/{tool_name}/invoke", summary="在线调用指定标准 MCP 工具")
def invoke_mcp_tool(
    tool_name: str,
    payload: McpInvokeRequest,
    request: Request,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    ctx: ParkToolContext = request.app.state.tool_context
    try:
        result = invoke_tool(ctx, tool_name, payload.arguments)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TypeError as exc:
        raise HTTPException(status_code=400, detail=f"工具参数不匹配：{exc}") from exc
    return {"tool_name": tool_name, "result": result}
