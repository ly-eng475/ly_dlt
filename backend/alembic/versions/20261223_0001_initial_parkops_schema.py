"""初始化园区智营罗盘（ParkOps Agent）核心业务与审计表结构基线。

Revision ID: 20261223_0001
Revises:
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

from app.db import models  # noqa: F401
from app.db.session import Base

revision = "20261223_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建全部核心业务表、父块表、工具调用日志表与审计账本表。"""
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    """回滚基线表结构（仅限空环境或受控演练使用）。"""
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
