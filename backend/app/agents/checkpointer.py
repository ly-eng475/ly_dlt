"""LangGraph 状态检查点（PostgreSQL PostgresSaver 与内存 MemorySaver）工厂。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

logger = logging.getLogger(__name__)


@dataclass
class CheckpointerBundle:
    """封装 Checkpointer 及其底层连接池，便于应用关闭时统一释放。"""

    checkpointer: Any
    pool: Any | None = None
    backend_type: str = "memory"
    _opened: bool = False

    def open_and_setup(self) -> None:
        """延迟打开 PostgreSQL 连接池并确保 checkpoint 表就绪（避免 import 时抢先起池）。"""
        if self.pool is not None and not self._opened:
            try:
                self.pool.open(wait=True, timeout=10.0)
                self.checkpointer.setup()
                self._opened = True
            except Exception as exc:
                logger.warning("打开 PostgresSaver 连接池失败: %s", exc)

    def close(self) -> None:
        if self.pool is not None and self._opened:
            try:
                self.pool.close()
            except Exception:
                pass
            finally:
                self._opened = False


def create_checkpointer(
    database_url: str,
    *,
    force_memory: bool = False,
    open_immediately: bool = False,
) -> CheckpointerBundle:
    """PostgreSQL 环境启用官方 PostgresSaver（autocommit 连接池），SQLite/隔离测试启用 MemorySaver。"""
    if force_memory or not database_url.startswith("postgresql"):
        return CheckpointerBundle(checkpointer=MemorySaver(), pool=None, backend_type="memory")

    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        dsn = (
            database_url.replace("postgresql+psycopg://", "postgresql://", 1)
            if database_url.startswith("postgresql+psycopg://")
            else database_url
        )
        pool = ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=6,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=False,
        )
        saver = PostgresSaver(pool)
        bundle = CheckpointerBundle(checkpointer=saver, pool=pool, backend_type="postgres")
        if open_immediately:
            bundle.open_and_setup()
        return bundle
    except Exception as exc:
        logger.warning("初始化 PostgresSaver 失败，已回退至 MemorySaver: %s", exc)
        return CheckpointerBundle(checkpointer=MemorySaver(), pool=None, backend_type="memory")
