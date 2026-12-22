"""阶段 2 自动化测试：ORM 建表、种子幂等性、JWT 登录、RBAC 权限隔离与基础 CRUD API。"""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed import seed_database
from app.main import create_app


def _build_client() -> TestClient:
    settings = Settings(_env_file=None)
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
        enable_scheduler=False,
    )
    return TestClient(app)


def _auth_header(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_seed_idempotency_and_staff_accounts() -> None:
    """种子数据重复执行应保持幂等，且系统预置 4 类工作人员角色账号。"""
    with _build_client() as client:
        with client.app.state.session_factory() as session:
            second_counts = seed_database(session)
        assert all(v == 0 for v in second_counts.values())

        accounts = client.get("/api/v1/auth/accounts").json()
        assert len(accounts) == 4
        assert {a["role"] for a in accounts} == {
            "leasing_manager",
            "approval_director",
            "service_specialist",
            "admin",
        }


def test_jwt_login_and_me_endpoint() -> None:
    """正确账号密码可登录获取 JWT 并查询当前身份；错误密码返回 401。"""
    with _build_client() as client:
        bad = client.post(
            "/api/v1/auth/login",
            json={"username": "chen_leasing", "password": "wrong-password"},
        )
        assert bad.status_code == 401

        ok = client.post(
            "/api/v1/auth/login",
            json={"username": "chen_leasing", "password": "Park@2026"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["user"]["display_name"] == "陈明远"
        assert body["user"]["role"] == "leasing_manager"

        me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["username"] == "chen_leasing"


def test_rbac_enforcement_on_units_and_settings() -> None:
    """RBAC 应阻止无权限角色新增房源或修改大模型系统设置。"""
    with _build_client() as client:
        buildings = client.get("/api/v1/buildings").json()
        assert len(buildings) == 3

        service_headers = _auth_header(client, "service_specialist")
        leasing_headers = _auth_header(client, "leasing_manager")
        admin_headers = _auth_header(client, "admin")

        # 企服专员不能新增房源 -> 403
        forbidden_unit = client.post(
            "/api/v1/units",
            headers=service_headers,
            json={
                "building_id": buildings[0]["id"],
                "unit_code": "A1-1201",
                "floor": 12,
                "area_sqm": 420.0,
                "floor_height_m": 4.2,
                "load_kn": 3.5,
                "list_rent_per_sqm": 98.0,
                "floor_rent_per_sqm": 82.0,
            },
        )
        assert forbidden_unit.status_code == 403

        # 招商专员可以新增房源 -> 201
        created_unit = client.post(
            "/api/v1/units",
            headers=leasing_headers,
            json={
                "building_id": buildings[0]["id"],
                "unit_code": "A1-1201",
                "floor": 12,
                "area_sqm": 420.0,
                "floor_height_m": 4.2,
                "load_kn": 3.5,
                "list_rent_per_sqm": 98.0,
                "floor_rent_per_sqm": 82.0,
                "tags": ["高层精装"],
            },
        )
        assert created_unit.status_code == 201
        assert created_unit.json()["unit_code"] == "A1-1201"

        # 招商专员不能修改系统大模型设置 -> 403
        forbidden_settings = client.put(
            "/api/v1/settings",
            headers=leasing_headers,
            json={"llm_base_url": "https://api.deepseek.com/v1", "llm_api_key": "sk-1234567890"},
        )
        assert forbidden_settings.status_code == 403

        # 园区管理员可更新系统设置且返回密钥脱敏
        updated_settings = client.put(
            "/api/v1/settings",
            headers=admin_headers,
            json={
                "llm_base_url": "https://api.deepseek.com/v1",
                "llm_api_key": "sk-abcdefgh1234",
                "llm_model": "deepseek-chat",
            },
        )
        assert updated_settings.status_code == 200
        cfg = updated_settings.json()
        assert cfg["llm_mode"] == "external"
        assert cfg["llm_has_api_key"] is True
        assert cfg["llm_api_key_masked"] == "sk-a****1234"
        assert "abcdefgh" not in cfg["llm_api_key_masked"]


def test_leads_tenants_and_dashboard_summary() -> None:
    """应完整支持招商线索、在园租户 CRUD 与仪表盘实时统计指标。"""
    with _build_client() as client:
        leasing_headers = _auth_header(client, "leasing_manager")
        service_headers = _auth_header(client, "service_specialist")

        summary = client.get("/api/v1/dashboard/summary").json()
        assert summary["total_units"] == 11
        assert summary["available_units"] == 6
        assert summary["leased_units"] == 5
        assert summary["total_policies"] == 6
        assert summary["active_tenants"] == 5
        assert summary["active_leads"] == 3

        # 录入新招商线索
        lead_resp = client.post(
            "/api/v1/leads",
            headers=leasing_headers,
            json={
                "company_name": "星云光子计算有限公司",
                "industry": "人工智能",
                "contact_name": "林书豪",
                "contact_phone": "13800138000",
                "required_area_sqm": 600.0,
                "budget_per_sqm": 95.0,
                "qualifications": ["高新技术企业"],
                "headcount": 55,
                "expected_move_in_date": str(date.today() + timedelta(days=30)),
            },
        )
        assert lead_resp.status_code == 201
        lead_id = lead_resp.json()["id"]

        patched = client.patch(
            f"/api/v1/leads/{lead_id}",
            headers=leasing_headers,
            json={"budget_per_sqm": 96.0},
        )
        assert patched.status_code == 200
        assert patched.json()["budget_per_sqm"] == 96.0

        # 更新在园租户扩租信号
        tenants = client.get("/api/v1/tenants").json()
        assert len(tenants) == 5
        assert tenants[0]["days_until_expiry"] <= 40

        updated_tenant = client.patch(
            f"/api/v1/tenants/{tenants[0]['id']}",
            headers=service_headers,
            json={"expansion_signal": True, "expansion_note": "研发团队扩容需增租 200㎡"},
        )
        assert updated_tenant.status_code == 200
        assert updated_tenant.json()["expansion_signal"] is True
