"""在园租户周期性自动巡检调度器（依赖 Redis 分布锁防止多副本重复扫描）。"""

from __future__ import annotations

import asyncio
import logging

from app.mcp_server.tools import ParkToolContext, tool_scan_tenant_alerts

logger = logging.getLogger(__name__)


class TenantInspectionScheduler:
    """后台异步定时巡检任务，周期扫描临期合同、政策申报与扩租信号。"""

    def __init__(self, tool_ctx: ParkToolContext, interval_seconds: int = 1800) -> None:
        self.tool_ctx = tool_ctx
        self.interval_seconds = max(30, interval_seconds)
        self._task: asyncio.Task[None] | None = None

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self.interval_seconds)
                await asyncio.to_thread(tool_scan_tenant_alerts, self.tool_ctx, 90)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("定时租户巡检执行异常（下个周期重试）: %s", exc)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
