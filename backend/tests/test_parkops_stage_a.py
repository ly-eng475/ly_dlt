"""重构阶段 A 自动化测试：扩容正式园区数据、4 角色 RBAC 硬隔离与基础台账 API。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed import seed_database
from app.main import create_app


def _build_client() -> TestClient:
    settings = Settings(
        _env_file=None,
        llm_base_url="",
        llm_api_key="",
        embedding_base_url="",
        embedding_api_key="",
        reranker_base_url="",
        reranker_api_key="",
    )
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    return TestClient(app)


def _auth_header(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_expanded_official_dataset_and_seed_idempotency() -> None:
    """扩容后的正式园区数据集应包含 6 楼宇、48 空间、32 企业、12 线索、10 政策、18 工单且幂等。"""
    with _build_client() as client:
        with client.app.state.session_factory() as db:
            second = seed_database(db)
        assert all(v == 0 for v in second.values())

        admin_h = _auth_header(client, "park_admin")
        summary = client.get("/api/v1/dashboard/summary", headers=admin_h).json()
        assert summary["total_buildings"] == 6
        assert summary["total_units"] == 48
        assert summary["leased_units"] == 32
        assert summary["available_units"] == 16
        assert summary["vacant_over_30d_units"] >= 9
        assert summary["active_tenants"] == 32
        assert summary["active_leads"] == 12
        assert summary["active_policies"] == 8  # 10 份中含 2 份过期对照
        assert len(summary["industry_distribution"]) >= 6

        units = client.get("/api/v1/units", headers=admin_h).json()
        assert any(u["unit_code"] == "B2-305" and u["status"] == "leased" for u in units)

        leads = client.get("/api/v1/leads", headers=admin_h).json()
        assert any(ld["company_name"] == "星云科技" for ld in leads)

        tickets = client.get("/api/v1/tickets", headers=admin_h).json()
        assert len(tickets) == 18
        assert {t["ticket_type"] for t in tickets} == {
            "policy_application",
            "enterprise_request",
            "repair_request",
        }


def test_rbac_staff_only_and_role_isolation() -> None:
    """系统仅限园区运营工作人员使用：拒绝 tenant_user，且 3 类内部岗位权限边界清晰。"""
    with _build_client() as client:
        # 1. 外部租户角色被服务端硬拒绝
        assert client.post("/api/v1/auth/switch-role", json={"role": "tenant_user"}).status_code == 403
        accounts = client.get("/api/v1/auth/accounts").json()
        assert len(accounts) == 3
        assert {a["role"] for a in accounts} == {"park_admin", "leasing_manager", "ops_dispatcher"}

        admin_h = _auth_header(client, "park_admin")
        leasing_h = _auth_header(client, "leasing_manager")
        dispatch_h = _auth_header(client, "ops_dispatcher")

        # 2. 园区内部工作人员均可查询经营看板、全园企业档案与全量工单
        assert client.get("/api/v1/dashboard/summary", headers=admin_h).status_code == 200
        assert len(client.get("/api/v1/tenants", headers=dispatch_h).json()) == 32
        assert len(client.get("/api/v1/tickets", headers=dispatch_h).json()) == 18

        # 3. 岗位隔离：物业调度员不可查看招商内部底价文档，招商经理不可管理账号
        dispatch_policies = client.get("/api/v1/policies", headers=dispatch_h).json()
        assert all(p["policy_code"] != "INT-2026-01" for p in dispatch_policies)
        assert client.get("/api/v1/auth/users", headers=leasing_h).status_code == 403
        assert client.get("/api/v1/auth/users", headers=admin_h).status_code == 200

        # 4. 系统模型配置统一以 .env 为只读单一信源
        cfg = client.get("/api/v1/settings", headers=admin_h).json()
        assert cfg["config_source"] == ".env"
        assert cfg["llm_mode"] == "local"
        probe = client.post("/api/v1/settings/test-models", headers=leasing_h)
        assert probe.status_code == 200
        assert probe.json()["overall_status"] == "local_only"
