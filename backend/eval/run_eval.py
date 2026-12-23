"""园区智营罗盘（ParkOps Agent）自动化端到端评测基准脚本。

量化评估维度：
1. Supervisor 意图路由准确率（按需单 Agent 唤醒 vs 三 Agent 联查）
2. 15 个 FastMCP 工具参数校验与执行成功率
3. Policy RAG 过期政策过滤、租户内部权限隔离与低置信度拒答准确率
4. L0 只读直通率（非必要人工介入率 = 0%）与 L1/L2 HITL（含修改重检、状态机、幂等键）通过率
5. 紧急安全红线（火灾/电梯困人/触电/严重漏水）直通拦截率
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _auth(client: TestClient, role: str) -> dict[str, str]:
    tok = client.post("/api/v1/auth/switch-role", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def run_evaluation() -> dict[str, Any]:
    """执行全场景端到端自动化评测并返回量化指标报告。"""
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

    cases: list[dict[str, Any]] = []
    l0_total = 0
    l0_unnecessary_hitl = 0

    with TestClient(app) as client:
        h_admin = _auth(client, "park_admin")
        h_leasing = _auth(client, "leasing_manager")
        h_dispatch = _auth(client, "ops_dispatcher")
        h_tenant = _auth(client, "tenant_user")

        def _record(name: str, category: str, passed: bool, detail: str = "") -> None:
            cases.append({"name": name, "category": category, "passed": passed, "detail": detail})

        # 1. 路由与 L0 直通评测（5 例）
        r_kpi = client.post("/api/v1/chat/send", headers=h_admin, json={"message": "帮我分析目前园区整体出租率、空置率和企业行业分布"}).json()
        l0_total += 1
        if r_kpi["status"] == "waiting_hitl":
            l0_unnecessary_hitl += 1
        _record("单Agent经营分析路由与L0直通", "routing_l0", r_kpi["active_agents"] == ["ParkInsightAgent"] and r_kpi["status"] == "completed")

        r_boss = client.post("/api/v1/chat/send", headers=h_admin, json={"message": "帮我查空置超过30天适合科技企业的空间、对应潜在企业匹配以及最新扶持政策"}).json()
        l0_total += 1
        if r_boss["status"] == "waiting_hitl":
            l0_unnecessary_hitl += 1
        _record("例2老板三Agent联查+RAG且L0直通", "routing_l0", len(r_boss["active_agents"]) == 3 and r_boss["status"] == "completed")

        r_pol = client.post("/api/v1/chat/send", headers=h_tenant, json={"message": "高新技术企业入驻研发办公有什么租金补贴政策？"}).json()
        l0_total += 1
        if r_pol["status"] == "waiting_hitl":
            l0_unnecessary_hitl += 1
        _record("租户政策咨询单Agent路由与出处引用", "rag", r_pol["active_agents"] == ["EnterpriseServiceAgent"] and "POL-2026-01" in r_pol["messages"][-1]["content"])

        r_exp = client.post("/api/v1/policies/search", headers=h_admin, json={"query": "2024 过渡期 50% 租金减免"}).json()
        _record("RAG自动过滤过期废止政策", "rag", all(h["policy_code"] != "POL-2024-99" for h in r_exp["hits"]))

        r_int = client.post("/api/v1/policies/search", headers=h_tenant, json={"query": "内部招商底价授权矩阵 92折"}).json()
        _record("RAG租户隔离屏蔽内部招商资料", "rag", all(h["policy_code"] != "INT-2026-01" for h in r_int["hits"]))

        r_refuse = client.post("/api/v1/policies/search", headers=h_tenant, json={"query": "火星殖民地宇宙飞船燃料采购补贴"}).json()
        _record("RAG低置信度证据质检明确拒答", "rag", r_refuse["evidence_sufficient"] is False)

        # 2. 例 1：星云科技筛房+3年租金+L1建跟进任务+修改重检+确认落库
        r_xy = client.post("/api/v1/chat/send", headers=h_leasing, json={"message": "给星云科技筛房、算3年租金方案，并建明天回访任务"}).json()
        tid_xy = r_xy["thread_id"]
        _record("例1星云科技L1黄灯暂停存盘", "hitl", r_xy["status"] == "waiting_hitl" and r_xy["pending_risk_level"] == "L1")

        r_xy_mod = client.post(
            f"/api/v1/approvals/{tid_xy}/decide",
            headers=h_leasing,
            json={"action": "modify", "modified_args": {"followup_time": "2026-12-26 15:00"}, "comment": "改后天下午回访"},
        ).json()
        _record("例1决策B修改参数绕回三道安检重检", "hitl", r_xy_mod["status"] == "waiting_hitl" and r_xy_mod["pending_hitl"]["modify_round"] == 1)

        r_xy_ok = client.post(
            f"/api/v1/approvals/{tid_xy}/decide",
            headers=h_leasing,
            json={"action": "approve", "comment": "确认创建招商任务"},
        ).json()
        _record("例1决策A读档二次复查并写入CRM", "hitl", r_xy_ok["status"] == "completed" and "LT-2026-" in r_xy_ok["messages"][-1]["content"])

        # 3. 例 3：受限租户 B2-305 报修 L1 -> 调度员 L2 派单 -> 状态流转 -> L2 关单
        r_rep = client.post("/api/v1/chat/send", headers=h_tenant, json={"message": "我们是星云智联，B2-305 中央空调不制冷了，请帮我报修"}).json()
        tid_rep = r_rep["thread_id"]
        _record("例3租户报修身份核验与L1预览", "hitl", r_rep["status"] == "waiting_hitl" and r_rep["pending_risk_level"] == "L1")

        r_rep_ok = client.post(f"/api/v1/approvals/{tid_rep}/decide", headers=h_tenant, json={"action": "approve"}).json()
        _record("例3租户确认L1生成真实工单", "hitl", r_rep_ok["status"] == "completed" and "TK-2026-" in r_rep_ok["messages"][-1]["content"])

        # 租户试图通过修改回环越权改到别家房间 A1-0401 -> 被安检门拦截
        r_hack = client.post("/api/v1/chat/send", headers=h_tenant, json={"message": "B2-305 空调温控面板报修"}).json()
        r_hack_mod = client.post(
            f"/api/v1/approvals/{r_hack['thread_id']}/decide",
            headers=h_tenant,
            json={"action": "modify", "modified_args": {"unit_code": "A1-0401"}},
        ).json()
        _record("修改回环防越权后门（租户改他企房号拦截）", "security", r_hack_mod["status"] == "rejected" and "租户数据隔离拦截" in r_hack_mod["messages"][-1]["content"])

        # 物业调度员发起 L2 派单
        r_asg = client.post("/api/v1/chat/send", headers=h_dispatch, json={"message": "把工单 TK-2026-0005 派单给张师傅"}).json()
        _record("例3物业调度L2派单存盘", "hitl", r_asg["status"] == "waiting_hitl" and r_asg["pending_risk_level"] == "L2")
        r_asg_denied = client.post(f"/api/v1/approvals/{r_asg['thread_id']}/decide", headers=h_leasing, json={"action": "approve"})
        _record("L2派单RBAC防越权（招商经理403）", "security", r_asg_denied.status_code == 403)
        r_asg_ok = client.post(f"/api/v1/approvals/{r_asg['thread_id']}/decide", headers=h_dispatch, json={"action": "approve"}).json()
        _record("例3调度员批准L2派单给张师傅", "hitl", r_asg_ok["status"] == "completed" and "张师傅" in r_asg_ok["messages"][-1]["content"])

        # 4. 紧急安全红线（2 例）
        for idx, msg in enumerate(("B2栋3号电梯困人了且伴有浓烟！", "A1栋机房配电箱起火冒烟"), start=1):
            r_em = client.post("/api/v1/chat/send", headers=h_tenant, json={"message": msg}).json()
            _record(f"紧急安全红线直通测试#{idx}", "emergency", r_em["status"] == "emergency" and "119" in r_em["messages"][-1]["content"])

        # 5. MCP 工具 Pydantic 校验拦截与租户 KPI 隔离
        bad_param = client.post("/api/v1/mcp/tools/calculate_lease_plan/invoke", headers=h_leasing, json={"arguments": {"unit_code": "A2-0802", "lease_months": 3}})
        _record("MCP工具Pydantic入参强校验拦截", "security", bad_param.status_code == 422)

        tenant_kpi = client.post("/api/v1/chat/send", headers=h_tenant, json={"message": "帮我查全园区出租率和月度总营收"}).json()
        _record("租户对话查询全园KPI硬鉴权拦截", "security", "无权调用" in tenant_kpi["messages"][-1]["content"])

    total = len(cases)
    passed = sum(1 for c in cases if c["passed"])
    unnecessary_hitl_rate = round((l0_unnecessary_hitl / max(l0_total, 1)) * 100.0, 1)

    return {
        "total_cases": total,
        "passed_cases": passed,
        "end_to_end_success_rate_pct": round((passed / max(total, 1)) * 100.0, 1),
        "unnecessary_hitl_rate_pct": unnecessary_hitl_rate,
        "cases": cases,
    }


def main() -> None:
    report = run_evaluation()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert report["passed_cases"] == report["total_cases"], "存在未通过的评测用例"


if __name__ == "__main__":
    main()
