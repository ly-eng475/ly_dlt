"""Stage E3 自动化测试：SSE 实时流式对话、最近多轮上下文追问记忆与阿里百炼 Reranker 兼容。"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.embeddings import RerankerService


def _make_client() -> TestClient:
    settings = Settings(_env_file=None, llm_base_url="", llm_api_key="")
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    return TestClient(app)


def _auth(client: TestClient, role: str) -> dict[str, str]:
    tok = client.post("/api/v1/auth/switch-role", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_sse_stream_chat_and_multiturn_followup_memory() -> None:
    """POST /chat/send/stream 应流式输出 session_init/trace/delta/done，且支持多轮追问沿用上轮房源。"""
    with _make_client() as client:
        h_leasing = _auth(client, "leasing_manager")

        # 第 1 轮：流式给星云科技筛房（L0 只读）
        stream_resp = client.post(
            "/api/v1/chat/send/stream",
            headers=h_leasing,
            json={"message": "帮星云科技筛房推荐合适空间"},
        )
        assert stream_resp.status_code == 200
        body = stream_resp.text
        assert "event: session_init" in body
        assert "event: trace" in body
        assert "event: delta" in body
        assert "event: done" in body

        # 提取第 1 轮 thread_id
        sessions = client.get("/api/v1/chat/sessions", headers=h_leasing).json()
        tid = sessions[0]["thread_id"]
        assert "A2-0802" in sessions[0]["messages"][-1]["content"]

        # 第 2 轮：纯追问「如果刚才那套签 5 年呢？」，验证结合 Redis/会话记忆自动测算 60 个月租赁方案
        r_followup = client.post(
            "/api/v1/chat/send",
            headers=h_leasing,
            json={"thread_id": tid, "message": "如果刚才那套签5年呢？"},
        )
        assert r_followup.status_code == 201
        data = r_followup.json()
        assert "AssetDecisionAgent" in data["active_agents"]
        assert "60 个月" in data["messages"][-1]["content"]
        assert "A2-0802" in data["messages"][-1]["content"]


def test_dashscope_reranker_protocol_adaptation(monkeypatch: Any) -> None:
    """配置阿里云百炼 DashScope Rerank 地址时应自动适配 input/parameters 请求与 output.results 响应格式。"""
    captured: dict[str, Any] = {}

    class _FakeResp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "output": {
                    "results": [
                        {"index": 1, "relevance_score": 0.91},
                        {"index": 0, "relevance_score": 0.42},
                    ]
                }
            }

    def fake_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: float) -> _FakeResp:
        captured["url"] = url
        captured["json"] = json
        return _FakeResp()

    monkeypatch.setattr("app.services.embeddings.httpx.post", fake_post)
    settings = Settings(
        _env_file=None,
        reranker_base_url="https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank",
        reranker_api_key="sk-dashscope-test",
        reranker_model="gte-rerank",
    )
    svc = RerankerService(settings)
    ranked = svc.rerank(
        "高新技术企业租金补贴",
        [
            {"title": "物业指南", "parent_content": "空调报修流程", "hybrid_score": 0.5},
            {"title": "补贴办法", "parent_content": "高新技术企业享30%租金补贴", "hybrid_score": 0.4},
        ],
    )
    assert "input" in captured["json"] and "parameters" in captured["json"]
    assert ranked[0]["title"] == "补贴办法"
    assert ranked[0]["rerank_score"] == 0.91
