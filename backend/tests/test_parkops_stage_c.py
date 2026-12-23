"""重构阶段 C 自动化测试：五步全景 LangGraph 流水线、3 大经典场景、修改回环重检、紧急红线与自动化评测。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from eval.run_eval import run_evaluation


def _build_client() -> TestClient:
    settings = Settings(_env_file=None)
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    return TestClient(app)


def _auth(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_scenario1_xingyun_modify_recheck_and_create_task() -> None:
    """例 1：星云科技筛房 + 3 年租金测算 + L1 建跟进任务 -> 修改绕回重检 -> 确认写库 + 审计留痕。"""
    with _build_client() as client:
        h_leasing = _auth(client, "leasing_manager")
        h_admin = _auth(client, "park_admin")

        r1 = client.post(
            "/api/v1/chat/send",
            headers=h_leasing,
            json={"message": "给星云科技筛房、算3年租金方案，并建明天回访任务"},
        )
        assert r1.status_code == 201
        s1 = r1.json()
        assert s1["active_agents"] == ["AssetDecisionAgent"]
        assert s1["status"] == "waiting_hitl"
        assert s1["pending_risk_level"] == "L1"
        assert s1["pending_hitl"]["tool_name"] == "create_leasing_followup_task"

        # 决策 B：修改回访时间 -> 强制绕回三道安检门重检并出新预览
        tid = s1["thread_id"]
        r_mod = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=h_leasing,
            json={
                "action": "modify",
                "modified_args": {"followup_time": "2026-12-26 14:00"},
                "comment": "改后天下午带看",
            },
        ).json()
        assert r_mod["status"] == "waiting_hitl"
        assert r_mod["pending_hitl"]["modify_round"] == 1
        assert r_mod["pending_hitl"]["preview_args"]["followup_time"] == "2026-12-26 14:00"

        # 决策 A：本人确认 -> 二次复查 + FastMCP 写库 + 审计留痕
        r_ok = client.post(
            f"/api/v1/approvals/{tid}/decide",
            headers=h_leasing,
            json={"action": "approve", "comment": "确认无误"},
        ).json()
        assert r_ok["status"] == "completed"
        assert "LT-2026-" in r_ok["messages"][-1]["content"]

        # 验证 SSE 轨迹流可带鉴权回放
        sse = client.get(f"/api/v1/chat/sessions/{tid}/events", headers=h_leasing)
        assert sse.status_code == 200
        assert "security_gate_passed" in sse.text

        # 验证已写入审计账本与招商跟进任务表
        audits = client.get("/api/v1/audit-logs", headers=h_admin).json()
        assert any(a["thread_id"] == tid and a["action_type"] == "mcp_write_executed" for a in audits)
        tasks = client.get("/api/v1/leasing-tasks", headers=h_leasing).json()
        assert any(t["company_name"] == "星云科技" and t["followup_time"] == "2026-12-26 14:00" for t in tasks)


def test_scenario2_boss_three_agents_l0_direct_without_hitl() -> None:
    """例 2：老板问空置超 30 天科技空间 + 匹配 + 扶持政策 -> 唤醒 3 Agent 且全 L0 直通无审批暂停。"""
    with _build_client() as client:
        h_admin = _auth(client, "park_admin")
        resp = client.post(
            "/api/v1/chat/send",
            headers=h_admin,
            json={"message": "帮我查空置超过30天适合科技企业的空间、配对潜在企业需求以及最新扶持政策"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert set(data["active_agents"]) == {
            "ParkInsightAgent",
            "AssetDecisionAgent",
            "EnterpriseServiceAgent",
        }
        assert data["status"] == "completed"
        assert data["pipeline_stage"] == "step3_l0_direct"
        last_reply = data["messages"][-1]["content"]
        assert "POL-2026-01" in last_reply
        assert "POL-2024-99" not in last_reply


def test_scenario3_staff_repair_l1_then_dispatcher_l2_and_emergency_redline() -> None:
    """例 3：企服人员代星云智联登记 B2-305 空调报修(L1) -> 调度员派单张师傅(L2) -> 关单(L2) + 紧急安全红线测试。"""
    with _build_client() as client:
        h_leasing = _auth(client, "leasing_manager")
        h_dispatch = _auth(client, "ops_dispatcher")

        # 1. 工作人员代星云智联发起 B2-305 空调报修 -> L1 确认 -> 建单
        r_rep = client.post(
            "/api/v1/chat/send",
            headers=h_leasing,
            json={"message": "代星云智联登记 B2-305 中央空调不制冷故障报修"},
        ).json()
        assert r_rep["status"] == "waiting_hitl"
        assert r_rep["pending_risk_level"] == "L1"
        assert r_rep["pending_hitl"]["scope_verification"]["verified_in_scope"] is True

        r_created = client.post(
            f"/api/v1/approvals/{r_rep['thread_id']}/decide",
            headers=h_leasing,
            json={"action": "approve", "comment": "确认提交报修单"},
        ).json()
        assert r_created["status"] == "completed"
        tickets = client.get("/api/v1/tickets?ticket_type=repair_request", headers=h_dispatch).json()
        newest_no = tickets[0]["ticket_no"]

        # 2. 物业调度员对该新工单发起 L2 派单给张师傅 -> 批准落库
        r_asg = client.post(
            "/api/v1/chat/send",
            headers=h_dispatch,
            json={"message": f"请把工单 {newest_no} 派单给张师傅处理"},
        ).json()
        assert r_asg["status"] == "waiting_hitl"
        assert r_asg["pending_risk_level"] == "L2"

        r_asg_ok = client.post(
            f"/api/v1/approvals/{r_asg['thread_id']}/decide",
            headers=h_dispatch,
            json={"action": "approve", "comment": "同意派单张师傅"},
        ).json()
        assert r_asg_ok["status"] == "completed"
        assert "张师傅" in r_asg_ok["messages"][-1]["content"]

        # 3. 推进至 resolved 后测试 L2 关单审批
        client.post(
            "/api/v1/mcp/tools/update_ticket_status/invoke",
            headers=h_dispatch,
            json={"arguments": {"ticket_no": newest_no, "new_status": "in_progress"}},
        )
        client.post(
            "/api/v1/mcp/tools/update_ticket_status/invoke",
            headers=h_dispatch,
            json={"arguments": {"ticket_no": newest_no, "new_status": "resolved", "resolution_summary": "已加氟清洗滤网"}},
        )
        r_cls = client.post(
            "/api/v1/chat/send",
            headers=h_dispatch,
            json={"message": f"工单 {newest_no} 已回访确认，请正式关单"},
        ).json()
        assert r_cls["status"] == "waiting_hitl"
        assert r_cls["pending_risk_level"] == "L2"
        r_cls_ok = client.post(
            f"/api/v1/approvals/{r_cls['thread_id']}/decide",
            headers=h_dispatch,
            json={"action": "approve"},
        ).json()
        assert r_cls_ok["status"] == "completed"

        # 4. 紧急安全红线：电梯困人直接跳出 AI 审批流
        r_em = client.post(
            "/api/v1/chat/send",
            headers=h_dispatch,
            json={"message": "急！B2栋货梯电梯困人了还有烟味！"},
        ).json()
        assert r_em["status"] == "emergency"
        assert r_em["pipeline_stage"] == "emergency_bypass"
        assert "119" in r_em["messages"][-1]["content"]


def test_automated_evaluation_benchmark_achieves_100_percent() -> None:
    """自动化评测套件全部场景指标应 100% 通过且非必要人工介入率为 0%。"""
    report = run_evaluation()
    assert report["total_cases"] >= 16
    assert report["passed_cases"] == report["total_cases"]
    assert report["end_to_end_success_rate_pct"] == 100.0
    assert report["unnecessary_hitl_rate_pct"] == 0.0
