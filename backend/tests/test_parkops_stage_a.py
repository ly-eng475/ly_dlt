"""重构阶段 A 自动化测试：扩容正式园区数据、4 角色 RBAC 硬隔离与基础台账 API。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed import seed_database
from app.main import create_app


def _build_client() -> TestClient:
    settings = Settings(_env_file=None)
    app = create_app(settings, database_url="sqlite+pysqlite:///:memory:")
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


def test_rbac_strict_tenant_isolation_and_settings_protection() -> None:
    """受限租户角色应被硬隔离：禁看园区 KPI、招商线索、他企档案与房源底价。"""
    with _build_client() as client:
        tenant_h = _auth_header(client, "tenant_user")
        admin_h = _auth_header(client, "park_admin")
        leasing_h = _auth_header(client, "leasing_manager")

        # 1. 受限租户禁看经营 KPI、招商线索与审计日志
        assert client.get("/api/v1/dashboard/summary", headers=tenant_h).status_code == 403
        assert client.get("/api/v1/leads", headers=tenant_h).status_code == 403
        assert client.get("/api/v1/tool-logs", headers=tenant_h).status_code == 403
        assert client.get("/api/v1/audit-logs", headers=tenant_h).status_code == 403

        # 2. 受限租户仅可见本企业档案与本企业工单
        my_tenants = client.get("/api/v1/tenants", headers=tenant_h).json()
        assert len(my_tenants) == 1
        assert my_tenants[0]["company_name"] == "星云智联科技有限公司"
        assert my_tenants[0]["unit_code"] == "B2-305"

        my_tickets = client.get("/api/v1/tickets", headers=tenant_h).json()
        assert len(my_tickets) >= 2
        assert all(t["company_name"] == "星云智联科技有限公司" for t in my_tickets)

        # 3. 房源列表中对租户脱敏隐藏底价
        tenant_units = client.get("/api/v1/units", headers=tenant_h).json()
        assert all(u["floor_rent_per_sqm"] is None for u in tenant_units)
        admin_units = client.get("/api/v1/units", headers=admin_h).json()
        assert all(u["floor_rent_per_sqm"] is not None for u in admin_units)

        # 4. 仅园区总经理可修改大模型与 Reranker 系统设置
        assert (
            client.put(
                "/api/v1/settings",
                headers=leasing_h,
                json={"llm_base_url": "https://api.deepseek.com/v1", "llm_api_key": "sk-1234567890"},
            ).status_code
            == 403
        )
        ok_cfg = client.put(
            "/api/v1/settings",
            headers=admin_h,
            json={
                "llm_base_url": "https://api.deepseek.com/v1",
                "llm_api_key": "sk-abcd1234efgh",
                "reranker_base_url": "https://api.siliconflow.cn/v1/rerank",
                "reranker_api_key": "sk-rerank-99887766",
            },
        )
        assert ok_cfg.status_code == 200
        body = ok_cfg.json()
        assert body["llm_mode"] == "external"
        assert body["reranker_has_api_key"] is True
        assert "1234" not in body["llm_api_key_masked"]
