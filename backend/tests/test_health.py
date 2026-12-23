"""健康检查接口、平台概览接口与基础设施探针测试。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.core import infra
from app.core.config import Settings
from app.core.infra import ServiceHealth
from app.main import create_app


def _make_test_client() -> TestClient:
    settings = Settings(_env_file=None)
    return TestClient(
        create_app(settings, database_url="sqlite+pysqlite:///:memory:", init_db_on_startup=False)
    )


def test_health_endpoint_returns_ok() -> None:
    """存活检查接口应稳定返回 200 与核心服务元信息。"""
    client = _make_test_client()
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["park_name"] == "星河智谷产业园"
    assert payload["version"] == "1.0.0"
    assert payload["llm_mode"] == "local"
    assert payload["timestamp"]


def test_system_overview_exposes_three_parkops_agents_and_15_mcp_tools() -> None:
    """平台概览接口应返回 ParkOps 3 核心专业 Agent 与 15 个 FastMCP 工具规划，且不含禁用模拟字样。"""
    client = _make_test_client()
    response = client.get("/api/v1/system/overview")
    assert response.status_code == 200
    payload = response.json()

    assert payload["park_name"] == "星河智谷产业园"
    assert payload["mcp"]["path"] == "/mcp"
    assert payload["mcp"]["planned_tool_count"] == 15

    agents = payload["agents"]
    assert len(agents) == 3
    assert [agent["key"] for agent in agents] == [
        "ParkInsightAgent",
        "AssetDecisionAgent",
        "EnterpriseServiceAgent",
    ]
    total_tools = sum(len(agent["tools"]) for agent in agents)
    assert total_tools == 15

    serialized = json.dumps(payload, ensure_ascii=False).lower()
    for forbidden in ("模拟", "mock", "demo"):
        assert forbidden not in serialized


def test_infra_health_endpoint_all_healthy(monkeypatch) -> None:
    """当三项基础设施均健康时，/api/v1/health/infra 整体状态应为 healthy。"""
    monkeypatch.setattr(
        infra,
        "check_postgres",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="PostgreSQL", status="healthy", latency_ms=3.2, detail="连接正常"
        ),
    )
    monkeypatch.setattr(
        infra,
        "check_redis",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="Redis", status="healthy", latency_ms=1.1, detail="PING 正常"
        ),
    )
    monkeypatch.setattr(
        infra,
        "check_milvus",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="Milvus", status="healthy", latency_ms=4.5, detail="向量服务就绪"
        ),
    )

    client = _make_test_client()
    response = client.get("/api/v1/health/infra")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert set(payload["services"].keys()) == {"postgres", "redis", "milvus"}


def test_infra_health_endpoint_degraded_when_any_service_unavailable(monkeypatch) -> None:
    """当任一中间件不可用时，整体状态应降级为 degraded。"""
    monkeypatch.setattr(
        infra,
        "check_postgres",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="PostgreSQL", status="healthy", latency_ms=2.0, detail="连接正常"
        ),
    )
    monkeypatch.setattr(
        infra,
        "check_redis",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="Redis", status="unavailable", latency_ms=10.0, detail="连接失败"
        ),
    )
    monkeypatch.setattr(
        infra,
        "check_milvus",
        lambda settings, timeout_seconds=2.0: ServiceHealth(
            name="Milvus", status="healthy", latency_ms=5.0, detail="向量服务就绪"
        ),
    )

    client = _make_test_client()
    response = client.get("/api/v1/health/infra")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["services"]["redis"]["status"] == "unavailable"


def test_infra_probes_handle_unreachable_ports_gracefully() -> None:
    """指向不可达端口时，三个基础设施探针都应快速返回 unavailable 而不抛出异常。"""
    unreachable_settings = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        postgres_port=1,
        redis_host="127.0.0.1",
        redis_port=1,
        milvus_host="127.0.0.1",
        milvus_port=1,
        milvus_health_port=1,
    )
    assert infra.check_postgres(unreachable_settings, timeout_seconds=1.0).status == "unavailable"
    assert infra.check_redis(unreachable_settings, timeout_seconds=0.5).status == "unavailable"
    assert infra.check_milvus(unreachable_settings, timeout_seconds=0.5).status == "unavailable"
