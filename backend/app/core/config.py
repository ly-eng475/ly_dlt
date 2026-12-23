"""应用环境配置加载与派生参数管理。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 兼容从项目根目录或 backend 目录启动时的 .env 自动加载
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ROOT_DIR = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """园区智营罗盘（ParkOps Agent）核心运行配置。"""

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_DIR / ".env"), str(_BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 基础服务信息
    app_name: str = "园区智营罗盘 · 产业园区 AI 智慧运营与企业服务协同平台"
    park_name: str = "星河智谷产业园"
    app_env: str = "development"
    api_version: str = "1.0.0"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    emergency_hotline: str = "022-88669119（24小时园区消控应急值班）/ 119"

    # PostgreSQL 配置
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "park_platform"
    postgres_user: str = "park_admin"
    postgres_password: str = "park_secret_2026"
    database_url: str = ""

    # Redis 配置
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_url: str = ""

    # Milvus 配置
    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_health_port: int = 9091
    milvus_collection: str = "parkops_policy_kb"

    # JWT 鉴权配置
    jwt_secret_key: str = "change-this-secret-key-before-production"
    jwt_expire_minutes: int = 720

    # OpenAI 兼容大模型配置（留空自动启用内置本地推理引擎）
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: float = 60.0
    llm_temperature: float = 0.2

    # BGE-M3 Embedding 接口配置（留空自动启用内置本地双路向量引擎）
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 256

    # BGE-Reranker-Large 精排接口配置（留空自动启用内置交叉特征精排引擎）
    reranker_base_url: str = ""
    reranker_api_key: str = ""
    reranker_model: str = "BAAI/bge-reranker-large"
    rag_confidence_threshold: float = 0.35

    @model_validator(mode="after")
    def _assemble_urls(self) -> "Settings":
        """当未显式传入连接串时，按单字段自动拼装 PG 与 Redis URL。"""
        if not self.database_url.strip():
            self.database_url = (
                f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
            )
        if not self.redis_url.strip():
            self.redis_url = f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """解析逗号分隔的允许跨域来源列表。"""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_mode(self) -> Literal["external", "local"]:
        """判断当前生效的大模型推理模式。"""
        if self.llm_api_key.strip() and self.llm_base_url.strip():
            return "external"
        return "local"

    @property
    def psycopg_dsn(self) -> str:
        """将 SQLAlchemy DSN 规范化为 psycopg 原生连接串。"""
        if self.database_url.startswith("postgresql+psycopg://"):
            return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    """获取进程级缓存的配置实例。"""
    return Settings()
