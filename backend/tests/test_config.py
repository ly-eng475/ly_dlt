"""配置加载与派生属性单元测试。"""

from app.core.config import Settings


def test_default_settings_assembly() -> None:
    """未显式指定连接串时应自动拼装 PostgreSQL 与 Redis URL，且默认启用内置本地引擎。"""
    settings = Settings(_env_file=None)
    assert settings.park_name == "星河智谷产业园"
    assert settings.llm_mode == "local"
    assert settings.database_url == (
        "postgresql+psycopg://park_admin:park_secret_2026@localhost:5432/park_platform"
    )
    assert settings.psycopg_dsn == (
        "postgresql://park_admin:park_secret_2026@localhost:5432/park_platform"
    )
    assert settings.redis_url == "redis://localhost:6379/0"
    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


def test_external_llm_mode_and_custom_overrides() -> None:
    """同时配置 LLM Base URL 与 API Key 时应切换为外部大模型模式，并保留显式 URL。"""
    settings = Settings(
        _env_file=None,
        llm_base_url="https://api.deepseek.com/v1",
        llm_api_key="sk-test-token",
        cors_origins="http://localhost:3000, https://park.example.com ",
        database_url="postgresql+psycopg://u:p@db.internal:5432/prod_db",
        redis_url="redis://cache.internal:6379/2",
    )
    assert settings.llm_mode == "external"
    assert settings.cors_origin_list == [
        "http://localhost:3000",
        "https://park.example.com",
    ]
    assert settings.psycopg_dsn == "postgresql://u:p@db.internal:5432/prod_db"
    assert settings.redis_url == "redis://cache.internal:6379/2"
