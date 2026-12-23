"""MCP 15 工具中心目录查询与三道安检门在线调试调用路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.db.models import User
from app.mcp_server.tools import ParkToolContext, invoke_tool

router = APIRouter(prefix="/api/v1/mcp", tags=["MCP 15 工具中心"])


class McpInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.get("/tools", summary="获取全部 15 个已注册标准 FastMCP 工具与调用统计")
def list_mcp_tools(
    request: Request,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    ctx: ParkToolContext = request.app.state.tool_context
    tools = ctx.registry.list_tools()
    return {
        "endpoint": "/mcp",
        "transport": "Streamable HTTP (FastMCP)",
        "total_tools": len(tools),
        "tools": tools,
    }


@router.post("/tools/{tool_name}/invoke", summary="经过三道安检门在线调用指定 MCP 工具")
def invoke_mcp_tool(
    tool_name: str,
    payload: McpInvokeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    ctx: ParkToolContext = request.app.state.tool_context
    result = invoke_tool(
        ctx,
        tool_name,
        payload.arguments,
        user_role=current_user.role,
        operator_username=current_user.username,
        user_tenant_id=current_user.tenant_id,
        thread_id="mcp-console",
    )
    if result.get("blocked_by_gate") == "rbac_permission":
        raise HTTPException(status_code=403, detail=result.get("error", "权限不足"))
    if result.get("blocked_by_gate") == "pydantic_validation":
        raise HTTPException(status_code=422, detail=result.get("error", "入参校验失败"))
    if result.get("blocked_by_gate") == "policy":
        raise HTTPException(status_code=404, detail=result.get("error", "工具不存在"))
    return {"tool_name": tool_name, "result": result}
