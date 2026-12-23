"""重构阶段 B 自动化测试：Policy RAG（父子分块/过期过滤/权限隔离/证据质检）与 15 个 FastMCP 工具及三道安检门。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _build_client() -> TestClient:
    settings = Settings(_env_file=None)
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
    )
    return TestClient(app)


def _auth_header(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_policy_rag_expired_filter_permission_isolation_and_insufficient_evidence() -> None:
    """Policy RAG 应自动过滤过期政策、对租户屏蔽内部资料、还原父块引用并在无依据时明确拒答。"""
    with _build_client() as client:
        admin_h = _auth_header(client, "park_admin")
        tenant_h = _auth_header(client, "tenant_user")

        # 1. 检索过期政策关键词：绝不可召回 POL-2024-99 / POL-2023-88
        exp_res = client.post(
            "/api/v1/policies/search",
            headers=admin_h,
            json={"query": "2024 过渡期 50% 租金减免 集成电路流片临时补贴"},
        ).json()
        returned_codes = {h["policy_code"] for h in exp_res["hits"]}
        assert "POL-2024-99" not in returned_codes
        assert "POL-2023-88" not in returned_codes

        # 2. 检索内部招商底价指引：总经理可见 INT-2026-01，受限租户完全不可见
        admin_internal = client.post(
            "/api/v1/policies/search",
            headers=admin_h,
            json={"query": "内部招商底价授权矩阵 92折 阶梯折扣"},
        ).json()
        assert admin_internal["evidence_sufficient"] is True
        assert any(h["policy_code"] == "INT-2026-01" for h in admin_internal["hits"])
        assert all(h.get("parent_content") and h.get("citation") for h in admin_internal["hits"])

        tenant_internal = client.post(
            "/api/v1/policies/search",
            headers=tenant_h,
            json={"query": "内部招商底价授权矩阵 92折 阶梯折扣"},
        ).json()
        assert all(h["policy_code"] != "INT-2026-01" for h in tenant_internal["hits"])

        # 3. 检索完全无关问题：证据质检必须拦截并明确拒答
        unrelated = client.post(
            "/api/v1/policies/search",
            headers=tenant_h,
            json={"query": "火星殖民地宇宙飞船星际燃料采购税收优惠"},
        ).json()
        assert unrelated["evidence_sufficient"] is False
        assert unrelated["hits"] == []
        assert "未检索到足够依据" in unrelated["fallback_notice"]


def test_15_fastmcp_tools_three_security_gates_state_machine_and_tool_logs() -> None:
    """验证 15 个 FastMCP 工具注册、/mcp/ 协议、三道安检门（入参/权限/分级）、状态机与 PG tool_call_logs。"""
    with _build_client() as client:
        admin_h = _auth_header(client, "park_admin")
        leasing_h = _auth_header(client, "leasing_manager")
        dispatch_h = _auth_header(client, "ops_dispatcher")
        tenant_h = _auth_header(client, "tenant_user")

        catalog = client.get("/api/v1/mcp/tools", headers=admin_h).json()
        assert catalog["total_tools"] == 15
        assert len(catalog["tools"]) == 15

        # 标准 FastMCP /mcp/ JSON-RPC tools/list（必须携带 Bearer JWT 令牌）
        mcp_resp = client.post(
            "/mcp/",
            headers={
                **admin_h,
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        assert mcp_resp.status_code == 200
        assert len(mcp_resp.json()["result"]["tools"]) == 15

        # 安检第 1 关：Pydantic 校验拦截非法参数（负租金）
        bad_args = client.post(
            "/api/v1/mcp/tools/calculate_lease_plan/invoke",
            headers=leasing_h,
            json={"arguments": {"unit_code": "A2-0802", "proposed_rent_per_sqm": -10}},
        )
        assert bad_args.status_code == 422

        # 安检第 2 关：受限租户调用经营 KPI 或查别家企业被 403 拦截
        assert (
            client.post(
                "/api/v1/mcp/tools/query_park_kpis/invoke",
                headers=tenant_h,
                json={"arguments": {}},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/mcp/tools/query_enterprise_profile/invoke",
                headers=tenant_h,
                json={"arguments": {"company_name": "云枢数据科技有限公司"}},
            ).status_code
            == 403
        )
        # 招商经理不能越权派单 -> 403
        assert (
            client.post(
                "/api/v1/mcp/tools/assign_ticket/invoke",
                headers=leasing_h,
                json={"arguments": {"ticket_no": "TK-2026-0005", "assignee_name": "张师傅"}},
            ).status_code
            == 403
        )

        # 正常调用：星云科技筛房 + 3年租金测算
        matched = client.post(
            "/api/v1/mcp/tools/match_enterprise_to_space/invoke",
            headers=leasing_h,
            json={"arguments": {"company_name": "星云科技"}},
        ).json()["result"]
        assert matched["matched_count"] >= 2
        top_unit = matched["recommendations"][0]["unit_code"]

        plan = client.post(
            "/api/v1/mcp/tools/calculate_lease_plan/invoke",
            headers=leasing_h,
            json={"arguments": {"unit_code": top_unit, "lease_months": 36}},
        ).json()["result"]
        assert plan["ok"] is True
        assert plan["lease_months"] == 36

        # 严格工单状态机：open 状态工单 TK-2026-0005 严禁直接关单
        bad_close = client.post(
            "/api/v1/mcp/tools/close_ticket/invoke",
            headers=dispatch_h,
            json={"arguments": {"ticket_no": "TK-2026-0005"}},
        ).json()["result"]
        assert bad_close["ok"] is False
        assert "状态机" in bad_close["error"]

        # 合法流转：open -> assigned -> in_progress -> resolved -> closed
        assert (
            client.post(
                "/api/v1/mcp/tools/assign_ticket/invoke",
                headers=dispatch_h,
                json={"arguments": {"ticket_no": "TK-2026-0005", "assignee_name": "张师傅"}},
            ).json()["result"]["status"]
            == "assigned"
        )
        assert (
            client.post(
                "/api/v1/mcp/tools/update_ticket_status/invoke",
                headers=dispatch_h,
                json={"arguments": {"ticket_no": "TK-2026-0005", "new_status": "in_progress"}},
            ).json()["result"]["status"]
            == "in_progress"
        )
        assert (
            client.post(
                "/api/v1/mcp/tools/update_ticket_status/invoke",
                headers=dispatch_h,
                json={"arguments": {"ticket_no": "TK-2026-0005", "new_status": "resolved", "resolution_summary": "已更换温控面板"}},
            ).json()["result"]["status"]
            == "resolved"
        )
        assert (
            client.post(
                "/api/v1/mcp/tools/close_ticket/invoke",
                headers=dispatch_h,
                json={"arguments": {"ticket_no": "TK-2026-0005"}},
            ).json()["result"]["status"]
            == "closed"
        )

        # 验证 PostgreSQL tool_call_logs 已记录完整审计日志（含成功与拦截记录）
        logs = client.get("/api/v1/tool-logs", headers=admin_h).json()
        assert len(logs) >= 8
        assert any(log["status"] == "rbac_permission" for log in logs)
        assert any(log["status"] == "pydantic_validation" for log in logs)
        assert any(log["status"] == "success" for log in logs)
