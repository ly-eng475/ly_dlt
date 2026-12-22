"""文本向量化服务（支持外部 OpenAI 兼容 Embedding 接口与内置本地中文特征向量引擎）。"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import struct
from typing import Sequence

from openai import OpenAI

from app.core.config import Settings

logger = logging.getLogger(__name__)

# 产业园区高频领域关键词增强表，提升本地确定性中文向量的检索区分度
_DOMAIN_KEYWORDS: tuple[str, ...] = (
    "人工智能",
    "软件信息",
    "集成电路",
    "智能制造",
    "机器人",
    "光电传感",
    "储能",
    "生物医药",
    "研发办公",
    "厂房",
    "独栋总部",
    "租金补贴",
    "税收返还",
    "人才奖励",
    "研发资助",
    "高新技术企业",
    "专精特新",
    "小巨人",
    "免租期",
    "扩租",
    "续租",
    "续约",
    "落户",
    "承重",
    "增容",
    "洁净车间",
    "冠名",
)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        if vec:
            vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def local_embed_text(text: str, dim: int = 256) -> list[float]:
    """基于中文字符 1-gram/2-gram 与领域词加权特征哈希生成确定性单位向量。"""
    cleaned = re.sub(r"\s+", "", (text or "").lower())
    vec = [0.0] * dim
    if not cleaned:
        vec[0] = 1.0
        return vec

    tokens: list[tuple[str, float]] = []
    # 中文与字母数字 1-gram / 2-gram
    for i, ch in enumerate(cleaned):
        tokens.append((f"1:{ch}", 1.0))
        if i + 1 < len(cleaned):
            tokens.append((f"2:{cleaned[i : i + 2]}", 1.8))

    # 英文/数字连续词项
    for word in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(word) >= 2:
            tokens.append((f"w:{word}", 2.2))

    # 产业园区核心业务词项加权
    for kw in _DOMAIN_KEYWORDS:
        if kw in text:
            tokens.append((f"kw:{kw}", 3.5))

    for token, weight in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        h1, h2 = struct.unpack("<II", digest)
        idx = h1 % dim
        sign = 1.0 if (h2 & 1) == 0 else -1.0
        vec[idx] += sign * weight

    return _l2_normalize(vec)


class EmbeddingService:
    """统一向量化入口：配置外部 Embedding API 时优先调接口，否则自动使用内置本地向量引擎。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.dim = settings.embedding_dim

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> list[list[float]]:
        """批量生成固定维度 L2 归一化向量。"""
        base_url = (
            (runtime_override or {}).get("embedding_base_url")
            or self.settings.embedding_base_url
            or ""
        ).strip()
        api_key = (
            (runtime_override or {}).get("embedding_api_key")
            or self.settings.embedding_api_key
            or ""
        ).strip()
        model = (
            (runtime_override or {}).get("embedding_model")
            or self.settings.embedding_model
            or "text-embedding-v3"
        ).strip()

        if base_url and api_key and texts:
            try:
                client = OpenAI(api_key=api_key, base_url=base_url, timeout=15.0)
                response = client.embeddings.create(model=model, input=list(texts))
                vectors: list[list[float]] = []
                for item in response.data:
                    raw = list(item.embedding)
                    if len(raw) >= self.dim:
                        adapted = raw[: self.dim]
                    else:
                        adapted = raw + [0.0] * (self.dim - len(raw))
                    vectors.append(_l2_normalize(adapted))
                return vectors
            except Exception as exc:
                logger.warning("外部 Embedding 接口调用失败，已回退至内置本地向量引擎: %s", exc)

        return [local_embed_text(t, dim=self.dim) for t in texts]

    def embed_query(
        self,
        text: str,
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> list[float]:
        """生成单条查询文本向量。"""
        return self.embed_texts([text], runtime_override=runtime_override)[0]
