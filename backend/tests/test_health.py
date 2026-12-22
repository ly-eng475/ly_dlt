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
    return TestClient(create_app(settings))


def test_health_endpoint_returns_ok() -> None:
    """存活检查接口应稳定返回 200 与核心服务元信息。"""
    client = _make_test_client()
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["park_name"] == "星河智谷产业园"
    assert payload["version"] == "0.1.0"
    assert payload["llm_mode"] == "local"
    assert payload["timestamp"]


def test_system_overview_exposes_three_agents_and_mcp_without_forbidden_words() -> None:
    """平台概览接口应返回正好 3 个核心 Agent 与 /mcp 端点信息，且不含禁用演示/模拟字样。"""
    client = _make_test_client()
    response = client.get("/api/v1/system/overview")
    assert response.status_code == 200
    payload = response.json()

    assert payload["park_name"] == "星河智谷产业园"
    assert payload["mcp"]["path"] == "/mcp"
    assert payload["mcp"]["planned_tool_count"] == 11

    agents = payload["agents"]
    assert len(agents) == 3
    assert [agent["key"] for agent in agents] == [
        "LeasingAdvisor",
        "ComplianceReview",
        "TenantOps",
    ]
    assert [agent["name"] for agent in agents] == [
        "招商方案 Agent",
        "合规风控 Agent",
        "企服运营 Agent",
    ]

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
    assert all(item["status"] == "healthy" for item in payload["services"].values())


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
    pg = infra.check_postgres(unreachable_settings, timeout_seconds=1.0)
    rd = infra.check_redis(unreachable_settings, timeout_seconds=0.5)
    mv = infra.check_milvus(unreachable_settings, timeout_seconds=0.5)

    assert pg.status == "unavailable"
    assert rd.status == "unavailable"
    assert mv.status == "unavailable"
