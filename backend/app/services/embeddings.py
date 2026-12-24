"""双路向量化（BGE-M3 Dense + Sparse）与精排（BGE-Reranker-Large）服务。

支持外部标准 API 接入；未配置外部 API Key 时自动使用内置本地确定性 Dense / Sparse 向量与交叉特征精排引擎，
确保无需下载 GB 级本地权重即可在真实 Milvus 上跑通完整 Dense + Sparse WeightedRanker + Rerank 全链路。
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import struct
from collections import Counter
from typing import Any, Sequence

import httpx
from openai import OpenAI

from app.core.config import Settings

logger = logging.getLogger(__name__)

_DOMAIN_KEYWORDS: tuple[str, ...] = (
    "人工智能",
    "软件信息",
    "集成电路",
    "智能制造",
    "机器人",
    "光电传感",
    "生物医药",
    "低空经济",
    "新能源",
    "研发办公",
    "中试厂房",
    "独栋总部",
    "租金补贴",
    "人才奖励",
    "人才激励",
    "高层次人才",
    "人才公寓",
    "研发资助",
    "算力券",
    "算力",
    "流片",
    "中试",
    "适航",
    "无人机",
    "绿色低碳",
    "光伏",
    "储能",
    "海外参展",
    "国际专利",
    "洁净室",
    "高新技术企业",
    "专精特新",
    "免租期",
    "空置",
    "空调",
    "风机盘管",
    "强弱电",
    "给排水",
    "物业维保",
    "应急",
    "消控室",
    "底价",
    "装修",
    "入驻",
    "报修",
    "工单",
)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        if vec:
            vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def _tokenize_chinese_terms(text: str) -> list[tuple[str, float]]:
    cleaned = re.sub(r"\s+", "", (text or "").lower())
    if not cleaned:
        return []
    tokens: list[tuple[str, float]] = []
    for i, ch in enumerate(cleaned):
        tokens.append((f"1:{ch}", 0.8))
        if i + 1 < len(cleaned):
            tokens.append((f"2:{cleaned[i : i + 2]}", 1.8))
    for word in re.findall(r"[a-z0-9\-_]+", (text or "").lower()):
        if len(word) >= 2:
            tokens.append((f"w:{word}", 2.2))
    for kw in _DOMAIN_KEYWORDS:
        if kw in text:
            tokens.append((f"kw:{kw}", 3.6))
    return tokens


def local_embed_dense(text: str, dim: int = 256) -> list[float]:
    """生成确定性 L2 归一化稠密向量（供 Milvus FLOAT_VECTOR COSINE 检索）。"""
    vec = [0.0] * dim
    tokens = _tokenize_chinese_terms(text)
    if not tokens:
        vec[0] = 1.0
        return vec
    for token, weight in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        h1, h2 = struct.unpack("<II", digest)
        idx = h1 % dim
        sign = 1.0 if (h2 & 1) == 0 else -1.0
        vec[idx] += sign * weight
    return _l2_normalize(vec)


def local_embed_sparse(text: str, vocab_size: int = 65536) -> dict[int, float]:
    """生成 BGE-M3 风格的稀疏词项权重向量 {token_id: weight}（供 Milvus SPARSE_FLOAT_VECTOR IP 检索）。"""
    tokens = _tokenize_chinese_terms(text)
    if not tokens:
        return {1: 1.0}
    counter: Counter[int] = Counter()
    for token, weight in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
        tid = (struct.unpack("<I", digest)[0] % (vocab_size - 1)) + 1
        counter[tid] += weight
    # 亚线性词频缩放 + L2 归一化，匹配 BM25/SPLADE 稀疏内积语义
    scaled = {tid: 1.0 + math.log(max(val, 1e-6)) for tid, val in counter.items()}
    norm = math.sqrt(sum(v * v for v in scaled.values())) or 1.0
    # 仅保留权重最高的 128 个词项以保持 Milvus 稀疏检索高效
    top_items = sorted(scaled.items(), key=lambda kv: kv[1], reverse=True)[:128]
    return {int(k): round(float(v / norm), 6) for k, v in top_items}


class EmbeddingService:
    """BGE-M3 双路向量服务（支持外部 Embedding API 与内置本地 Dense+Sparse 引擎）。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.dim = settings.embedding_dim

    def embed_dense(
        self,
        texts: Sequence[str],
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> list[list[float]]:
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
            or "BAAI/bge-m3"
        ).strip()

        if base_url and api_key and texts:
            try:
                client = OpenAI(api_key=api_key, base_url=base_url, timeout=15.0)
                response = client.embeddings.create(model=model, input=list(texts))
                vectors: list[list[float]] = []
                for item in response.data:
                    raw = list(item.embedding)
                    adapted = raw[: self.dim] if len(raw) >= self.dim else raw + [0.0] * (self.dim - len(raw))
                    vectors.append(_l2_normalize(adapted))
                return vectors
            except Exception as exc:
                logger.warning("外部 BGE-M3 Embedding 接口失败，已切换本地稠密向量引擎: %s", exc)

        return [local_embed_dense(t, dim=self.dim) for t in texts]

    def embed_sparse(self, texts: Sequence[str]) -> list[dict[int, float]]:
        return [local_embed_sparse(t) for t in texts]

    def test_connection(self) -> dict[str, Any]:
        """实时探测 .env 中配置的 BGE-M3 Embedding API 连通性与耗时。"""
        import time

        base_url = self.settings.embedding_base_url.strip()
        api_key = self.settings.embedding_api_key.strip()
        model = self.settings.embedding_model.strip() or "BAAI/bge-m3"
        if not (base_url and api_key):
            return {
                "service": "embedding",
                "label": "向量模型（BGE-M3 Embedding）",
                "mode": "local",
                "status": "fallback_local",
                "model": model,
                "base_url": base_url,
                "latency_ms": None,
                "detail": "未在根目录 .env 填写 EMBEDDING_BASE_URL 与 EMBEDDING_API_KEY，当前使用内置本地 Dense+Sparse 引擎。",
            }
        started = time.perf_counter()
        try:
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=12.0)
            resp = client.embeddings.create(model=model, input=["园区政策连通性探测"])
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            dim = len(resp.data[0].embedding) if resp.data else 0
            return {
                "service": "embedding",
                "label": "向量模型（BGE-M3 Embedding）",
                "mode": "external",
                "status": "connected",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部 Embedding 接口连通成功，原始向量维度 {dim}（入库适配维度 {self.dim}）。",
            }
        except Exception as exc:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "service": "embedding",
                "label": "向量模型（BGE-M3 Embedding）",
                "mode": "external",
                "status": "error",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部 Embedding 接口调用失败（检索将自动降级本地向量引擎）：{exc}",
            }


class RerankerService:
    """BGE-Reranker-Large 精排服务（外部标准 Rerank API 优先，未配 Key 时启用本地交叉特征精排）。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        if not candidates:
            return []

        base_url = (
            (runtime_override or {}).get("reranker_base_url")
            or self.settings.reranker_base_url
            or ""
        ).strip()
        api_key = (
            (runtime_override or {}).get("reranker_api_key")
            or self.settings.reranker_api_key
            or ""
        ).strip()
        model = (
            (runtime_override or {}).get("reranker_model")
            or self.settings.reranker_model
            or "BAAI/bge-reranker-large"
        ).strip()

        if base_url and api_key:
            try:
                docs_payload = [str(c.get("parent_content") or c.get("snippet") or "") for c in candidates]
                is_dashscope = "dashscope" in base_url.lower() or "aliyuncs.com" in base_url.lower()
                req_body = (
                    {
                        "model": model,
                        "input": {"query": query, "documents": docs_payload},
                        "parameters": {"top_n": len(candidates), "return_documents": False},
                    }
                    if is_dashscope
                    else {
                        "model": model,
                        "query": query,
                        "documents": docs_payload,
                        "top_n": len(candidates),
                    }
                )
                resp = httpx.post(
                    base_url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_body,
                    timeout=12.0,
                )
                if resp.status_code == 200:
                    resp_json = resp.json()
                    data = (
                        (resp_json.get("output") or {}).get("results")
                        if is_dashscope and isinstance(resp_json.get("output"), dict)
                        else resp_json.get("results")
                    ) or []
                    score_map = {int(item["index"]): float(item["relevance_score"]) for item in data}
                    for idx, cand in enumerate(candidates):
                        cand["rerank_score"] = round(score_map.get(idx, float(cand.get("hybrid_score", 0.0))), 4)
                    candidates.sort(key=lambda x: x["rerank_score"], reverse=True)
                    return candidates
            except Exception as exc:
                logger.warning("外部 BGE-Reranker 接口失败，已切换本地交叉特征精排: %s", exc)

        # 本地确定性中文交叉精排：融合双路召回分 + 领域词覆盖率 + 有效词组/双字重合 + 标题命中
        q_stripped = re.sub(r"[？?！!，,。.\s的了吗呢有什么请问帮我查一下]+", " ", query.lower()).strip()
        q_clean = re.sub(r"\s+", "", q_stripped)
        q_bigrams = {q_clean[i : i + 2] for i in range(max(0, len(q_clean) - 1))}
        q_terms = {t for t in re.findall(r"[\u4e00-\u9fff]{2,6}|[a-z0-9\-]+", q_stripped)}
        q_domain = [kw for kw in _DOMAIN_KEYWORDS if kw in query]

        for cand in candidates:
            doc_text = f"{cand.get('title', '')} {cand.get('parent_content') or cand.get('snippet', '')}"
            doc_lower = doc_text.lower()
            doc_clean = re.sub(r"\s+", "", doc_lower)
            title_lower = str(cand.get("title", "")).lower()

            bigram_overlap = (
                sum(1 for bg in q_bigrams if bg in doc_clean) / max(len(q_bigrams), 1)
                if q_bigrams
                else 0.0
            )
            term_overlap = (
                sum(1 for tm in q_terms if tm in doc_lower) / max(len(q_terms), 1)
                if q_terms
                else 0.0
            )
            domain_hit = (
                sum(1 for kw in q_domain if kw in doc_text) / max(len(q_domain), 1)
                if q_domain
                else 0.0
            )
            title_bonus = (
                0.10
                if (
                    any(tm in title_lower for tm in q_terms)
                    or any(kw in str(cand.get("title", "")) for kw in q_domain)
                )
                else 0.0
            )
            hybrid_raw = float(cand.get("hybrid_score", 0.0))

            # 若无领域词命中且双字与词组均无有效重叠，强压分数触发证据质检拒答
            if domain_hit == 0.0 and term_overlap == 0.0 and bigram_overlap < 0.14:
                final_score = round(min(0.22, hybrid_raw * 0.25), 4)
            else:
                final_score = round(
                    min(
                        0.99,
                        hybrid_raw * 0.36
                        + bigram_overlap * 0.22
                        + term_overlap * 0.14
                        + domain_hit * 0.32
                        + title_bonus,
                    ),
                    4,
                )
            cand["rerank_score"] = final_score

        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)
        return candidates

    def test_connection(self) -> dict[str, Any]:
        """实时探测 .env 中配置的 BGE-Reranker 精排 API 连通性与耗时。"""
        import time

        base_url = self.settings.reranker_base_url.strip()
        api_key = self.settings.reranker_api_key.strip()
        model = self.settings.reranker_model.strip() or "BAAI/bge-reranker-large"
        if not (base_url and api_key):
            return {
                "service": "reranker",
                "label": "精排模型（BGE-Reranker-Large）",
                "mode": "local",
                "status": "fallback_local",
                "model": model,
                "base_url": base_url,
                "latency_ms": None,
                "detail": "未在根目录 .env 填写 RERANKER_BASE_URL 与 RERANKER_API_KEY，当前使用内置本地交叉特征精排引擎。",
            }
        started = time.perf_counter()
        try:
            is_dashscope = "dashscope" in base_url.lower() or "aliyuncs.com" in base_url.lower()
            req_body = (
                {
                    "model": model,
                    "input": {
                        "query": "高新技术企业租金补贴",
                        "documents": ["高新技术企业可享受最高 25% 租金补贴"],
                    },
                    "parameters": {"top_n": 1, "return_documents": False},
                }
                if is_dashscope
                else {
                    "model": model,
                    "query": "高新技术企业租金补贴",
                    "documents": ["高新技术企业可享受最高 25% 租金补贴"],
                    "top_n": 1,
                }
            )
            resp = httpx.post(
                base_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=req_body,
                timeout=12.0,
            )
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            if resp.status_code == 200:
                return {
                    "service": "reranker",
                    "label": "精排模型（BGE-Reranker-Large）",
                    "mode": "external",
                    "status": "connected",
                    "model": model,
                    "base_url": base_url,
                    "latency_ms": elapsed,
                    "detail": "外部 Reranker 精排接口连通成功（HTTP 200）。",
                }
            return {
                "service": "reranker",
                "label": "精排模型（BGE-Reranker-Large）",
                "mode": "external",
                "status": "error",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部 Reranker 返回 HTTP {resp.status_code}：{resp.text[:160]}",
            }
        except Exception as exc:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "service": "reranker",
                "label": "精排模型（BGE-Reranker-Large）",
                "mode": "external",
                "status": "error",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部 Reranker 接口调用失败（检索将自动降级本地精排引擎）：{exc}",
            }
