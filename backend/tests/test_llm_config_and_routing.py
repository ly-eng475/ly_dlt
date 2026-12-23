"""全链路大模型配置源（.env）、Supervisor 外部路由/汇总与自动降级测试。"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.llm_client import ParkLLMClient


def test_external_llm_structured_routing_and_reply_with_fallback(monkeypatch: Any) -> None:
    """配置外部大模型时应优先走外部 JSON 路由与答复生成；接口异常时无缝降级内置引擎。"""
    settings = Settings(
        _env_file=None,
        llm_base_url="https://api.deepseek.com/v1",
        llm_api_key="sk-test-1234567890",
        llm_model="deepseek-chat",
        llm_timeout_seconds=10.0,
    )
    client = ParkLLMClient(settings)
    assert client.is_external_enabled is True

    # 1. 模拟外部大模型返回合法结构化路由 JSON
    def fake_route_call(*args: Any, **kwargs: Any) -> tuple[str | None, str | None]:
        return (
            json.dumps(
                {
                    "active_agents": ["AssetDecisionAgent", "EnterpriseServiceAgent"],
                    "need_vacant_spaces": True,
                    "need_policy_rag": True,
                    "min_vacant_days": 30,
                    "write_action": None,
                },
                ensure_ascii=False,
            ),
            None,
        )

    monkeypatch.setattr(client, "_call_external", fake_route_call)
    routed = client.route_and_extract_intent(
        user_message="看看空置很久的科技办公房和配套补贴政策",
        user_role="park_admin",
        session_ctx={},
    )
    assert routed is not None
    agents, intent, engine_label = routed
    assert agents == ["AssetDecisionAgent", "EnterpriseServiceAgent"]
    assert intent["need_vacant_spaces"] is True
    assert intent["need_policy_rag"] is True
    assert intent["min_vacant_days"] == 30
    assert "deepseek-chat" in engine_label

    # 2. 模拟外部大模型返回真实汇报文本
    monkeypatch.setattr(
        client,
        "_call_external",
        lambda *a, **kw: ("基于真实工具查询，园区整体出租率 66.7%，建议优先去化空置超 30 天房源。", None),
    )
    reply = client.synthesize_supervisor_reply(
        user_message="园区经营情况如何",
        active_agents=["ParkInsightAgent"],
        outputs={
            "ParkInsightAgent": {
                "kpis": {
                    "occupancy_rate_pct": 66.7,
                    "vacancy_rate_pct": 33.3,
                    "leased_units": 32,
                    "total_units": 48,
                    "enterprise_count": 32,
                    "monthly_rent_revenue_wan": 268.5,
                    "vacant_units": 16,
                    "vacant_area_sqm": 12000,
                    "vacant_over_30d_units": 9,
                }
            }
        },
    )
    assert "66.7%" in reply
    assert "外部大模型 (deepseek-chat)" in client.last_reply_engine

    # 3. 模拟外部大模型超时/故障，应自动降级至内置本地引擎
    monkeypatch.setattr(client, "_call_external", lambda *a, **kw: (None, "ConnectTimeout"))
    assert (
        client.route_and_extract_intent(
            user_message="查空置房",
            user_role="park_admin",
            session_ctx={},
        )
        is None
    )
    assert "降级" in client.last_route_engine

    fallback_reply = client.synthesize_supervisor_reply(
        user_message="园区经营情况如何",
        active_agents=["ParkInsightAgent"],
        outputs={
            "ParkInsightAgent": {
                "kpis": {
                    "occupancy_rate_pct": 66.7,
                    "vacancy_rate_pct": 33.3,
                    "leased_units": 32,
                    "total_units": 48,
                    "enterprise_count": 32,
                    "monthly_rent_revenue_wan": 268.5,
                    "vacant_units": 16,
                    "vacant_area_sqm": 12000,
                    "vacant_over_30d_units": 9,
                }
            }
        },
    )
    assert "66.7%" in fallback_reply
    assert "内置本地引擎" in client.last_reply_engine


def test_settings_readonly_and_connectivity_endpoint_reflects_external_config(monkeypatch: Any) -> None:
    """/api/v1/settings 应只读反映 .env 配置，/settings/test-models 应返回真实探测状态。"""
    settings = Settings(
        _env_file=None,
        llm_base_url="https://api.deepseek.com/v1",
        llm_api_key="sk-abcd1234efgh",
        llm_model="deepseek-chat",
    )
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    monkeypatch.setattr(
        app.state.llm_client,
        "test_connection",
        lambda: {
            "service": "llm",
            "label": "推理大模型（OpenAI 兼容）",
            "mode": "external",
            "status": "connected",
            "model": "deepseek-chat",
            "base_url": "https://api.deepseek.com/v1",
            "latency_ms": 182.5,
            "detail": "外部大模型连通成功，返回样例：「OK」",
        },
    )

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/switch-role", json={"role": "park_admin"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        cfg = client.get("/api/v1/settings", headers=headers).json()
        assert cfg["config_source"] == ".env"
        assert cfg["llm_mode"] == "external"
        assert cfg["llm_has_api_key"] is True
        assert "1234" not in cfg["llm_api_key_masked"]

        # PUT 接口已关闭，统一由 .env 管理
        assert client.put("/api/v1/settings", headers=headers, json={}).status_code == 405

        probe = client.post("/api/v1/settings/test-models", headers=headers).json()
        assert probe["overall_status"] == "connected"
        llm_item = next(item for item in probe["results"] if item["service"] == "llm")
        assert llm_item["status"] == "connected"
        assert llm_item["latency_ms"] == 182.5
