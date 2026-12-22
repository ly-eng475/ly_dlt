"""阶段 5 自动化测试：入驻交付看板流转、日常企服 AI 分诊、在园巡检预警与 HITL #4 续租审批。"""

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


def test_workorder_kanban_status_progression_and_ai_ticket_dispatch() -> None:
    """应支持工单看板状态流转及不同诉求类型的智能分诊派单。"""
    with _build_client() as client:
        service_h = _auth_header(client, "service_specialist")

        orders = client.get("/api/v1/workorders").json()
        assert len(orders) >= 3
        target_order = next(o for o in orders if o["status"] == "todo")

        # 看板推进 todo -> in_progress -> done
        moved = client.patch(
            f"/api/v1/workorders/{target_order['id']}",
            headers=service_h,
            json={"status": "in_progress"},
        )
        assert moved.status_code == 200
        assert moved.json()["status"] == "in_progress"

        done = client.patch(
            f"/api/v1/workorders/{target_order['id']}",
            headers=service_h,
            json={"status": "done"},
        )
        assert done.status_code == 200
        assert done.json()["status"] == "done"

        # 测试 3 类日常企服工单智能分诊
        tenants = client.get("/api/v1/tenants").json()
        tid = tenants[0]["id"]

        t1 = client.post(
            "/api/v1/tickets/dispatch",
            headers=service_h,
            json={
                "tenant_id": tid,
                "title": "A1-0402 机房空调漏水报修",
                "description": "机房精密空调出现渗水故障，请尽快安排工程师排查。",
            },
        )
        assert t1.status_code == 201
        wo1 = t1.json()["workorder"]
        assert wo1["department"] == "物业工程部"
        assert wo1["priority"] == "high"
        assert wo1["sla_hours"] == 12

        t2 = client.post(
            "/api/v1/tickets/dispatch",
            headers=service_h,
            json={
                "tenant_id": tid,
                "title": "申请专精特新与高新技术企业研发补贴辅导",
                "description": "企业今年新获认定，想咨询最新政策申报材料与兑现节点。",
            },
        )
        assert t2.status_code == 201
        wo2 = t2.json()["workorder"]
        assert wo2["department"] == "企业服务部"
        assert wo2["category"] == "政策申报"
        assert "XH-POL" in wo2["sop_summary"]

        t3 = client.post(
            "/api/v1/tickets/dispatch",
            headers=service_h,
            json={
                "tenant_id": tid,
                "title": "新增 8 名研发人员人脸门禁与车牌月卡",
                "description": "新入职员工需开通 A1 栋梯控与地库车牌识别。",
            },
        )
        assert t3.status_code == 201
        wo3 = t3.json()["workorder"]
        assert wo3["department"] == "信息化部"
        assert wo3["category"] == "IT网络门禁"


def test_tenant_alert_scan_and_renewal_hitl_gate4_workflow() -> None:
    """手动巡检应识别临期、扩租与政策机会三类预警，并完整跑通 HITL #4 续租优惠审批闭环。"""
    with _build_client() as client:
        service_h = _auth_header(client, "service_specialist")
        director_h = _auth_header(client, "approval_director")

        scan_resp = client.post(
            "/api/v1/alerts/scan",
            headers=service_h,
            json={"expiring_days_threshold": 90},
        )
        assert scan_resp.status_code == 200
        alerts = scan_resp.json()["alerts"]
        alert_types = {a["alert_type"] for a in alerts}
        assert {"lease_expiring", "expansion_signal", "policy_opportunity"}.issubset(alert_types)

        expiring_alert = next(a for a in alerts if a["alert_type"] == "lease_expiring")

        # 发起续约优惠多 Agent 审批流 -> 暂停在 HITL #4 (renewal_approval)
        renew_resp = client.post(
            f"/api/v1/alerts/{expiring_alert['id']}/generate-renewal",
            headers=service_h,
            json={"proposed_discount_pct": 6.0, "proposed_free_months": 2},
        )
        assert renew_resp.status_code == 201
        run = renew_resp.json()
        tid = run["thread_id"]
        assert run["status"] == "waiting_approval"
        assert run["pending_gate"] == "renewal_approval"
        assert run["required_role"] == "approval_director"
        assert "续约与稳企优惠方案" in run["proposal_markdown"]

        # 企服专员不能越权审批续租优惠 -> 403
        denied = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=service_h,
            json={"decision": "approve"},
        )
        assert denied.status_code == 403

        # 审批主管放行 -> 预警变为 resolved，租户状态变为 renewing，并自动派发续租跟进工单
        approved = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=director_h,
            json={"decision": "approve", "comment": "同意续约稳企方案，尽快推进签署"},
        )
        assert approved.status_code == 200
        completed = approved.json()
        assert completed["status"] == "completed"
        assert completed["result_payload"]["renewal_workorder"]["department"] in ("企业服务部", "法务财务部")

        updated_alerts = client.get("/api/v1/alerts").json()
        matched_alert = next(a for a in updated_alerts if a["id"] == expiring_alert["id"])
        assert matched_alert["status"] == "resolved"

        tenant = client.get(f"/api/v1/tenants/{expiring_alert['tenant_id']}").json()
        assert tenant["status"] == "renewing"
