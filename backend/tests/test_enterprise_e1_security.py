"""Stage E1 企业级生产安全加固测试：全接口鉴权、生产硬开关、账号管理、改密、限流与 /mcp 鉴权。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.rate_limit import reset_local_rate_limits
from app.main import create_app


def _make_dev_client() -> TestClient:
    reset_local_rate_limits()
    settings = Settings(
        _env_file=None,
        app_env="development",
        llm_base_url="",
        llm_api_key="",
        rate_limit_login_per_min=5,
        rate_limit_chat_per_min=10,
    )
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    return TestClient(app)


def test_production_env_rejects_default_jwt_secret_and_disables_role_switch() -> None:
    """生产环境禁止默认弱 JWT 密钥，且强制禁用免密 switch-role 与 accounts 列表。"""
    weak_settings = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key="change-this-secret-key-before-production",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app(
            weak_settings,
            database_url="sqlite+pysqlite:///:memory:",
            use_in_memory_vector_store=True,
            enable_redis=False,
            use_memory_checkpointer=True,
        )

    strong_settings = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key="prod-super-strong-random-jwt-secret-key-2026",
        auto_seed=True,
        enable_dev_role_switch=True,  # 即使显式设为 True，production 也必须强禁用
    )
    app = create_app(
        strong_settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    with TestClient(app) as client:
        cfg = client.get("/api/v1/auth/config").json()
        assert cfg["app_env"] == "production"
        assert cfg["dev_role_switch_enabled"] is False
        assert client.get("/api/v1/auth/accounts").status_code == 403
        assert client.post("/api/v1/auth/switch-role", json={"role": "park_admin"}).status_code == 403


def test_all_business_and_mcp_endpoints_require_jwt() -> None:
    """所有业务、RAG、MCP 端点和 SSE 事件流均必须拒绝匿名访问（401）。"""
    with _make_dev_client() as client:
        assert client.get("/api/v1/dashboard/summary").status_code == 401
        assert client.get("/api/v1/buildings").status_code == 401
        assert client.get("/api/v1/units").status_code == 401
        assert client.get("/api/v1/policies").status_code == 401
        assert client.post("/api/v1/policies/search", json={"query": "补贴"}).status_code == 401
        assert client.get("/api/v1/mcp/tools").status_code == 401
        assert client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401
        assert client.get("/api/v1/chat/sessions/ops-none/events").status_code == 401


def test_user_management_change_password_and_login_rate_limit() -> None:
    """管理员应可创建/停用/重置账号，用户可修改密码，多次错误登录触发 429 限流。"""
    with _make_dev_client() as client:
        admin_tok = client.post("/api/v1/auth/switch-role", json={"role": "park_admin"}).json()["access_token"]
        admin_h = {"Authorization": f"Bearer {admin_tok}"}

        # 创建新招商经理账号
        created = client.post(
            "/api/v1/auth/users",
            headers=admin_h,
            json={
                "username": "li_leasing",
                "password": "ParkUser2026",
                "display_name": "李招商",
                "role": "leasing_manager",
                "department": "招商部",
            },
        )
        assert created.status_code == 201
        uid = created.json()["id"]

        # 使用新密码正式登录并修改个人密码
        login_ok = client.post("/api/v1/auth/login", json={"username": "li_leasing", "password": "ParkUser2026"})
        assert login_ok.status_code == 200
        user_h = {"Authorization": f"Bearer {login_ok.json()['access_token']}"}

        chg = client.post(
            "/api/v1/auth/change-password",
            headers=user_h,
            json={"old_password": "ParkUser2026", "new_password": "NewPass2026"},
        )
        assert chg.status_code == 200
        assert client.post("/api/v1/auth/login", json={"username": "li_leasing", "password": "NewPass2026"}).status_code == 200

        # 管理员停用该账号后，原有令牌即刻失效
        dis = client.patch(f"/api/v1/auth/users/{uid}", headers=admin_h, json={"is_active": False})
        assert dis.status_code == 200 and dis.json()["is_active"] is False
        assert client.get("/api/v1/auth/me", headers=user_h).status_code == 401

        # 管理员重置密码并重新启用
        assert client.post(f"/api/v1/auth/users/{uid}/reset-password", headers=admin_h, json={"new_password": "ResetPass2026"}).status_code == 200
        assert client.patch(f"/api/v1/auth/users/{uid}", headers=admin_h, json={"is_active": True}).status_code == 200

        # 验证登录防爆破限流（超过 5 次/分钟返回 429）
        statuses = [
            client.post("/api/v1/auth/login", json={"username": "brute_target", "password": "wrong"}).status_code
            for _ in range(6)
        ]
        assert statuses[-1] == 429
