"""阶段 4 自动化测试：LangGraph 3 核心 Agent 招商工作流、HITL 审批断点、SSE 事件流与方案书导出。"""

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
        use_memory_checkpointer=True,
        enable_scheduler=False,
    )
    return TestClient(app)


def _auth_header(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_compliant_leasing_full_lifecycle_hitl_and_onboarding_split() -> None:
    """合规线索应走完 LeasingAdvisor -> ComplianceReview -> HITL#2 定稿 -> HITL#3 拆单 -> TenantOps 建单闭环。"""
    with _build_client() as client:
        leasing_h = _auth_header(client, "leasing_manager")
        service_h = _auth_header(client, "service_specialist")

        leads = client.get("/api/v1/leads").json()
        ai_lead = next(item for item in leads if "领航智算" in item["company_name"])

        # 启动多 Agent 招商方案工作流
        start_resp = client.post(
            "/api/v1/workflows/leasing/start",
            headers=leasing_h,
            json={"lead_id": ai_lead["id"], "free_months": 1},
        )
        assert start_resp.status_code == 201
        run = start_resp.json()
        thread_id = run["thread_id"]

        # 预算 92 >= 底价 82，合规直接放行并停在 HITL #2 方案书定稿确认
        assert run["status"] == "waiting_approval"
        assert run["pending_gate"] == "proposal_confirm"
        assert run["required_role"] == "leasing_manager"
        assert "星河智谷产业园定制招商入驻方案书" in run["proposal_markdown"]
        assert len(run["trace_events"]) >= 8

        # 验证在线编辑方案书并导出 Markdown
        edited_md = run["proposal_markdown"] + "\n\n补充条款：提供 10 个固定地下车位优惠。\n"
        patch_resp = client.patch(
            f"/api/v1/workflows/{thread_id}/proposal",
            headers=leasing_h,
            json={"proposal_markdown": edited_md},
        )
        assert patch_resp.status_code == 200

        export_resp = client.get(f"/api/v1/workflows/{thread_id}/proposal/export")
        assert export_resp.status_code == 200
        assert "补充条款" in export_resp.text

        # 验证 SSE 历史轨迹流可正常回放
        sse_resp = client.get(f"/api/v1/workflows/{thread_id}/events")
        assert sse_resp.status_code == 200
        assert "mcp_tool_call" in sse_resp.text
        assert "stream_end" in sse_resp.text

        # HITL #2：招商专员确认定稿 -> 进入 HITL #3 企服入驻拆单确认
        step2 = client.post(
            f"/api/v1/approvals/{thread_id}/decide",
            headers=leasing_h,
            json={"decision": "approve", "comment": "方案条款核对无误"},
        )
        assert step2.status_code == 200
        run2 = step2.json()
        assert run2["status"] == "waiting_approval"
        assert run2["pending_gate"] == "onboarding_confirm"
        assert run2["required_role"] == "service_specialist"

        # 招商专员不能越权审批企服拆单 -> 403
        forbidden = client.post(
            f"/api/v1/approvals/{thread_id}/decide",
            headers=leasing_h,
            json={"decision": "approve"},
        )
        assert forbidden.status_code == 403

        # HITL #3：企服专员放行 -> TenantOps 自动锁定房源、建租户档案并拆建 4 张入驻工单
        step3 = client.post(
            f"/api/v1/approvals/{thread_id}/decide",
            headers=service_h,
            json={"decision": "approve", "comment": "同意下发跨部门交付工单"},
        )
        assert step3.status_code == 200
        run3 = step3.json()
        assert run3["status"] == "completed"
        assert len(run3["result_payload"]["onboarding_workorders"]) == 4
        assert run3["result_payload"]["created_tenant_id"] is not None

        # 验证线索已变为 contracted 且在园租户档案已建立
        updated_lead = client.get(f"/api/v1/leads/{ai_lead['id']}").json()
        assert updated_lead["status"] == "contracted"
        tenants = client.get("/api/v1/tenants").json()
        assert any(t["company_name"] == ai_lead["company_name"] for t in tenants)


def test_below_floor_rent_triggers_director_hitl_and_rejection_branch() -> None:
    """超底价线索应触发审批主管特批卡点（HITL #1），验证角色拦截、调价批准与驳回分支。"""
    with _build_client() as client:
        leasing_h = _auth_header(client, "leasing_manager")
        director_h = _auth_header(client, "approval_director")

        leads = client.get("/api/v1/leads").json()
        robot_lead = next(item for item in leads if "擎天精密机器人" in item["company_name"])

        # 1. 触发超底价特批（预算 50 < B2 底价 54）
        start_resp = client.post(
            "/api/v1/workflows/leasing/start",
            headers=leasing_h,
            json={"lead_id": robot_lead["id"], "proposed_rent_per_sqm": 50.0, "free_months": 1},
        )
        assert start_resp.status_code == 201
        run = start_resp.json()
        tid = run["thread_id"]
        assert run["status"] == "waiting_approval"
        assert run["pending_gate"] == "discount_approval"
        assert run["required_role"] == "approval_director"

        # 招商专员不能越权特批 -> 403
        denied = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=leasing_h,
            json={"decision": "approve"},
        )
        assert denied.status_code == 403

        # 待审批列表可按角色过滤出该条特批
        pending_director = client.get("/api/v1/approvals/pending?role=approval_director").json()
        assert any(item["thread_id"] == tid for item in pending_director)

        # 审批主管核准并调价为 53.0 元/㎡·月 -> 推进至 HITL #2 方案定稿
        approved = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=director_h,
            json={
                "decision": "approve",
                "adjusted_rent_per_sqm": 53.0,
                "adjusted_free_months": 2,
                "comment": "考虑到专精特新机器人链主企业，同意特批 53 元并给 2 个月免租",
            },
        )
        assert approved.status_code == 200
        run_after = approved.json()
        assert run_after["pending_gate"] == "proposal_confirm"
        assert run_after["result_payload"]["quote"]["proposed_rent_per_sqm"] == 53.0
        assert run_after["result_payload"]["quote"]["free_months"] == 2

        # 2. 验证驳回分支
        start2 = client.post(
            "/api/v1/workflows/leasing/start",
            headers=leasing_h,
            json={"lead_id": robot_lead["id"], "proposed_rent_per_sqm": 48.0, "free_months": 1},
        ).json()
        rejected = client.post(
            f"/api/v1/approvals/{start2['thread_id']}/decide",
            headers=director_h,
            json={"decision": "reject", "comment": "单价过低，请重新洽谈"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["status"] == "rejected"
