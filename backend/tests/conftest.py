"""pytest 全局测试隔离配置：确保单元测试绝不因本地 .env 真实 API Key 而意外外呼扣费。"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_model_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    """在每个测试前清除外部模型环境变量，保障单元测试确定性且零外呼消耗。"""
    for key in (
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "EMBEDDING_BASE_URL",
        "EMBEDDING_API_KEY",
        "EMBEDDING_MODEL",
        "RERANKER_BASE_URL",
        "RERANKER_API_KEY",
        "RERANKER_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    # 常规单元测试默认采用 lite 基准规模保持极速，专项扩容测试显式传 seed_scale="full"
    monkeypatch.setenv("SEED_SCALE", "lite")
