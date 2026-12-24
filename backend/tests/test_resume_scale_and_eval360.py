"""简历级全量数据规模（12,316 条）、后端分页总数头与 360 组评测套件专项测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.models import (
    Building,
    Lead,
    LeasingFollowupTask,
    PolicyDocument,
    ServiceTicket,
    Tenant,
    Unit,
)
from app.db.seed import seed_database
from app.db.seed_scale import TARGET_COUNTS
from app.main import create_app
from eval.benchmark_360 import build_benchmark_360
from eval.run_eval import run_evaluation


def test_full_scale_seed_and_pagination_headers() -> None:
    """验证 SEED_SCALE=full 精准初始化 12,316 条核心业务数据、幂等性以及列表分页 X-Total-Count。"""
    settings = Settings(
        _env_file=None,
        seed_scale="full",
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

    with TestClient(app) as client:
        with app.state.session_factory() as db:
            actual = {
                "buildings": db.scalar(select(func.count(Building.id))) or 0,
                "units": db.scalar(select(func.count(Unit.id))) or 0,
                "tenants": db.scalar(select(func.count(Tenant.id))) or 0,
                "leads": db.scalar(select(func.count(Lead.id))) or 0,
                "leasing_tasks": db.scalar(select(func.count(LeasingFollowupTask.id))) or 0,
                "tickets": db.scalar(select(func.count(ServiceTicket.id))) or 0,
                "policies": db.scalar(select(func.count(PolicyDocument.id))) or 0,
            }
            for key, expected in TARGET_COUNTS.items():
                assert actual[key] == expected, f"{key}: 期望 {expected}, 实际 {actual[key]}"
            assert sum(actual.values()) == 12316

            # 二次幂等执行不应重复新增
            second_run = seed_database(db, scale="full")
            assert sum(second_run.values()) == 0

        tok = client.post("/api/v1/auth/switch-role", json={"role": "park_admin"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # 校验经营看板汇总与全量规模一致
        summary = client.get("/api/v1/dashboard/summary", headers=headers).json()
        assert summary["total_buildings"] == 16
        assert summary["total_units"] == 640
        assert summary["active_tenants"] == 136
        assert summary["active_leads"] == 1200
        assert summary["total_leasing_tasks"] == 1800
        assert summary["total_tickets"] == 8500
        assert summary["total_policies"] == 24

        # 校验 5 个核心业务列表接口分页与 X-Total-Count 响应头
        for path, expected_total in (
            ("/api/v1/units?limit=20&offset=0", 640),
            ("/api/v1/leads?limit=18&offset=18", 1200),
            ("/api/v1/leasing-tasks?limit=20&offset=0", 1800),
            ("/api/v1/tenants?limit=18&offset=0", 136),
            ("/api/v1/tickets?limit=20&offset=40", 8500),
        ):
            r = client.get(path, headers=headers)
            assert r.status_code == 200
            assert int(r.headers["X-Total-Count"]) == expected_total
            assert len(r.json()) in (18, 20)


def test_benchmark_360_structure_and_quick_eval() -> None:
    """验证 360 组端到端评测集结构完整，且快速全链路抽测 36 组高准确率通过。"""
    cases = build_benchmark_360()
    assert len(cases) == 360

    report = run_evaluation(quick=True, seed_scale="full", write_report=False)
    assert report["total_cases"] == 36
    assert report["end_to_end_success_rate"] >= 95.0
    assert report["mcp_param_accuracy"] >= 95.0
    assert report["slot_extraction_accuracy"] >= 95.0
    assert report["unnecessary_hitl_rate"] == 0.0
