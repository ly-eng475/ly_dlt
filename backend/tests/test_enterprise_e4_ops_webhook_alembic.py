"""Stage E4 生产部署底座测试：X-Request-ID 追踪、企微/钉钉/飞书 Webhook 告警联动与 Alembic 迁移。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.core.config import Settings
from app.main import create_app
from app.services.notifier import build_webhook_payload


def test_request_id_header_and_webhook_alerts_for_emergency_and_l2(monkeypatch: Any) -> None:
    """每个响应应包含 X-Request-ID；触发紧急安全红线和 L2 待审批时应自动推送 Webhook 告警。"""
    sent_alerts: list[dict[str, Any]] = []

    class _FakeResp:
        status_code = 200
        text = "ok"

    def fake_post(url: str, json: dict[str, Any], timeout: float) -> _FakeResp:
        sent_alerts.append({"url": url, "payload": json})
        return _FakeResp()

    monkeypatch.setattr("app.services.notifier.httpx.post", fake_post)

    # 校验三类主流群机器人消息体适配
    assert build_webhook_payload(
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc",
        title="测试",
        content="正文",
    )["msgtype"] == "markdown"
    assert "text" in build_webhook_payload(
        "https://oapi.dingtalk.com/robot/send?access_token=abc",
        title="测试",
        content="正文",
    )["markdown"]
    assert build_webhook_payload(
        "https://open.feishu.cn/open-apis/bot/v2/hook/abc",
        title="测试",
        content="正文",
    )["msg_type"] == "text"

    settings = Settings(
        _env_file=None,
        llm_base_url="",
        llm_api_key="",
        alert_webhook_url="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=parkops",
    )
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers.get("X-Request-ID", "").startswith("req-")

        tok_leasing = client.post("/api/v1/auth/switch-role", json={"role": "leasing_manager"}).json()["access_token"]
        tok_dispatch = client.post("/api/v1/auth/switch-role", json={"role": "ops_dispatcher"}).json()["access_token"]

        # 触发紧急安全红线 -> 推送第 1 条群告警
        r_em = client.post(
            "/api/v1/chat/send",
            headers={"Authorization": f"Bearer {tok_leasing}"},
            json={"message": "A1栋机房配电箱起火冒烟！"},
        )
        assert r_em.status_code == 201 and r_em.json()["status"] == "emergency"
        assert len(sent_alerts) == 1
        assert "紧急安全红线" in sent_alerts[0]["payload"]["markdown"]["content"]

        # 触发 L2 工单派单待审批 -> 推送第 2 条群告警
        r_l2 = client.post(
            "/api/v1/chat/send",
            headers={"Authorization": f"Bearer {tok_dispatch}"},
            json={"message": "把工单 TK-2026-0005 派单给张师傅"},
        )
        assert r_l2.status_code == 201 and r_l2.json()["pending_risk_level"] == "L2"
        assert len(sent_alerts) == 2
        assert "L2 审批待办" in sent_alerts[1]["payload"]["markdown"]["content"]


def test_alembic_upgrade_head_creates_complete_parkops_schema(tmp_path: Path) -> None:
    """在全新数据库上运行 alembic upgrade head 应成功建立全部核心业务与审计表。"""
    db_file = tmp_path / "alembic_verify.sqlite3"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    expected = {
        "users",
        "buildings",
        "units",
        "tenants",
        "leads",
        "policy_documents",
        "policy_parent_chunks",
        "service_tickets",
        "leasing_followup_tasks",
        "chat_sessions",
        "tool_call_logs",
        "audit_logs",
        "alembic_version",
    }
    assert expected.issubset(tables)
