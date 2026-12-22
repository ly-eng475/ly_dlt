"""SQLAlchemy 引擎、会话工厂与 FastAPI 数据库依赖。"""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """全部 ORM 模型的声明基类。"""


def create_db_engine(database_url: str) -> Engine:
    """根据连接串创建可移植的 SQLAlchemy 引擎（兼容 PostgreSQL 与 SQLite 内存测试）。"""
    if database_url.startswith("sqlite"):
        kwargs: dict[str, object] = {
            "connect_args": {"check_same_thread": False},
            "future": True,
        }
        if ":memory:" in database_url:
            kwargs["poolclass"] = StaticPool
        return create_engine(database_url, **kwargs)
    return create_engine(database_url, pool_pre_ping=True, future=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """创建与指定引擎绑定的会话工厂。"""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """导入全部模型并建表（幂等操作）。"""
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db(request: Request) -> Generator[Session, None, None]:
    """FastAPI 请求级数据库会话依赖。"""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
