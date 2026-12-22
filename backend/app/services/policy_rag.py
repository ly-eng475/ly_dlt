"""产业政策文档解析、切片、Milvus 向量存储与混合检索（RAG）服务。"""

from __future__ import annotations

import io
import logging
import math
import re
from typing import Any, Protocol

from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import PolicyDocument
from app.services.embeddings import EmbeddingService

logger = logging.getLogger(__name__)


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> str:
    """从上传的 MD / TXT / PDF 文件字节流提取纯文本。"""
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
        if not text:
            raise ValueError("PDF 文件未能提取到有效文本内容")
        return text

    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            text = raw_bytes.decode(encoding).strip()
            if text:
                return text
        except UnicodeDecodeError:
            continue
    raise ValueError("无法解码上传文档，请确认文件为 UTF-8 / GBK 文本或标准 PDF")


def chunk_policy_text(text: str, chunk_size: int = 380, overlap: int = 60) -> list[str]:
    """按标题与段落切分产业政策正文，并保留章节标题上下文。"""
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", normalized) if p.strip()]
    chunks: list[str] = []
    current_heading = ""
    buffer = ""

    for para in paragraphs:
        if para.startswith("#") or re.match(r"^第[一二三四五六七八九十百]+[章节条]", para):
            lines = para.split("\n", 1)
            current_heading = lines[0].lstrip("#").strip()

        candidate = f"{buffer}\n{para}".strip() if buffer else para
        if len(candidate) <= chunk_size:
            buffer = candidate
            continue

        if buffer:
            chunks.append(buffer)
        if len(para) <= chunk_size:
            prefix = f"【{current_heading}】" if current_heading and current_heading not in para else ""
            buffer = f"{prefix}{para}"
        else:
            start = 0
            step = max(1, chunk_size - overlap)
            while start < len(para):
                piece = para[start : start + chunk_size].strip()
                if piece:
                    prefix = (
                        f"【{current_heading}】"
                        if current_heading and current_heading not in piece
                        else ""
                    )
                    chunks.append(f"{prefix}{piece}")
                start += step
            buffer = ""

    if buffer:
        chunks.append(buffer)
    return chunks


class PolicyVectorStore(Protocol):
    """政策向量存储抽象接口（支持真实 Milvus 与测试内存库）。"""

    def ensure_collection(self) -> None: ...

    def upsert_policy_chunks(self, policy_id: int, records: list[dict[str, Any]]) -> None: ...

    def delete_policy_chunks(self, policy_id: int) -> None: ...

    def search(self, query_vector: list[float], limit: int = 12) -> list[dict[str, Any]]: ...


class InMemoryPolicyVectorStore:
    """进程内余弦相似度向量存储（用于隔离单元测试）。"""

    def __init__(self) -> None:
        self._records: dict[int, dict[str, Any]] = {}

    def ensure_collection(self) -> None:
        return None

    def upsert_policy_chunks(self, policy_id: int, records: list[dict[str, Any]]) -> None:
        self.delete_policy_chunks(policy_id)
        for rec in records:
            self._records[int(rec["chunk_id"])] = dict(rec)

    def delete_policy_chunks(self, policy_id: int) -> None:
        to_delete = [cid for cid, rec in self._records.items() if rec["policy_id"] == policy_id]
        for cid in to_delete:
            self._records.pop(cid, None)

    def search(self, query_vector: list[float], limit: int = 12) -> list[dict[str, Any]]:
        scored: list[tuple[float, dict[str, Any]]] = []
        q_norm = math.sqrt(sum(v * v for v in query_vector)) or 1.0
        for rec in self._records.values():
            vec = rec["vector"]
            dot = sum(a * b for a, b in zip(query_vector, vec))
            v_norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            score = dot / (q_norm * v_norm)
            scored.append((score, rec))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "policy_id": rec["policy_id"],
                "policy_code": rec["policy_code"],
                "title": rec["title"],
                "category": rec["category"],
                "chunk_index": rec["chunk_index"],
                "content": rec["content"],
                "vector_score": round(float(score), 4),
            }
            for score, rec in scored[:limit]
        ]


class MilvusPolicyVectorStore:
    """基于 pymilvus MilvusClient 的真实 Milvus 政策向量存储。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.collection_name = settings.milvus_collection
        self.dim = settings.embedding_dim
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            from pymilvus import MilvusClient

            uri = f"http://{self.settings.milvus_host}:{self.settings.milvus_port}"
            self._client = MilvusClient(uri=uri, timeout=5.0)
        return self._client

    def ensure_collection(self) -> None:
        from pymilvus import DataType

        client = self._get_client()
        if client.has_collection(self.collection_name):
            client.load_collection(self.collection_name)
            return

        schema = client.create_schema(auto_id=False, enable_dynamic_field=True)
        schema.add_field(field_name="chunk_id", datatype=DataType.INT64, is_primary=True)
        schema.add_field(field_name="policy_id", datatype=DataType.INT64)
        schema.add_field(field_name="policy_code", datatype=DataType.VARCHAR, max_length=64)
        schema.add_field(field_name="title", datatype=DataType.VARCHAR, max_length=256)
        schema.add_field(field_name="category", datatype=DataType.VARCHAR, max_length=64)
        schema.add_field(field_name="chunk_index", datatype=DataType.INT64)
        schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=4096)
        schema.add_field(field_name="vector", datatype=DataType.FLOAT_VECTOR, dim=self.dim)

        index_params = client.prepare_index_params()
        index_params.add_index(
            field_name="vector",
            index_type="FLAT",
            metric_type="COSINE",
        )
        client.create_collection(
            collection_name=self.collection_name,
            schema=schema,
            index_params=index_params,
        )
        client.load_collection(self.collection_name)

    def upsert_policy_chunks(self, policy_id: int, records: list[dict[str, Any]]) -> None:
        self.ensure_collection()
        self.delete_policy_chunks(policy_id)
        if not records:
            return
        client = self._get_client()
        sanitized = [
            {
                "chunk_id": int(r["chunk_id"]),
                "policy_id": int(r["policy_id"]),
                "policy_code": str(r["policy_code"])[:64],
                "title": str(r["title"])[:256],
                "category": str(r["category"])[:64],
                "chunk_index": int(r["chunk_index"]),
                "content": str(r["content"])[:4000],
                "vector": [float(v) for v in r["vector"]],
            }
            for r in records
        ]
        client.upsert(collection_name=self.collection_name, data=sanitized)
        client.load_collection(self.collection_name)

    def delete_policy_chunks(self, policy_id: int) -> None:
        client = self._get_client()
        if not client.has_collection(self.collection_name):
            return
        client.delete(collection_name=self.collection_name, filter=f"policy_id == {int(policy_id)}")

    def search(self, query_vector: list[float], limit: int = 12) -> list[dict[str, Any]]:
        self.ensure_collection()
        client = self._get_client()
        results = client.search(
            collection_name=self.collection_name,
            data=[[float(v) for v in query_vector]],
            anns_field="vector",
            limit=limit,
            output_fields=[
                "policy_id",
                "policy_code",
                "title",
                "category",
                "chunk_index",
                "content",
            ],
        )
        if not results:
            return []
        hits: list[dict[str, Any]] = []
        for item in results[0]:
            entity = item.get("entity", {})
            distance = item.get("distance", 0.0)
            hits.append(
                {
                    "policy_id": int(entity.get("policy_id", 0)),
                    "policy_code": str(entity.get("policy_code", "")),
                    "title": str(entity.get("title", "")),
                    "category": str(entity.get("category", "")),
                    "chunk_index": int(entity.get("chunk_index", 0)),
                    "content": str(entity.get("content", "")),
                    "vector_score": round(float(distance), 4),
                }
            )
        return hits


class PolicyRAGService:
    """产业政策切片入库与混合检索服务（Milvus 向量相似度 + PG 标量过滤 + 关键词重排）。"""

    def __init__(
        self,
        settings: Settings,
        vector_store: PolicyVectorStore | None = None,
    ) -> None:
        self.settings = settings
        self.embedding = EmbeddingService(settings)
        self.vector_store: PolicyVectorStore = vector_store or MilvusPolicyVectorStore(settings)

    def index_policy(
        self,
        policy: PolicyDocument,
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> int:
        """切分单份政策正文并写入向量存储，返回切片数。"""
        chunks = chunk_policy_text(policy.content)
        if not chunks:
            return 0
        vectors = self.embedding.embed_texts(chunks, runtime_override=runtime_override)
        records = [
            {
                "chunk_id": policy.id * 10_000 + idx,
                "policy_id": policy.id,
                "policy_code": policy.policy_code,
                "title": policy.title,
                "category": policy.category,
                "chunk_index": idx,
                "content": chunk_text,
                "vector": vec,
            }
            for idx, (chunk_text, vec) in enumerate(zip(chunks, vectors))
        ]
        self.vector_store.upsert_policy_chunks(policy.id, records)
        return len(records)

    def delete_policy(self, policy_id: int) -> None:
        """从向量存储删除指定政策的所有切片。"""
        self.vector_store.delete_policy_chunks(policy_id)

    def sync_all_policies(self, db: Session) -> int:
        """启动时确保 PostgreSQL 中所有有效政策均已写入向量库。"""
        policies = db.scalars(
            select(PolicyDocument).where(PolicyDocument.status == "active").order_by(PolicyDocument.id)
        ).all()
        total_chunks = 0
        for policy in policies:
            count = self.index_policy(policy)
            if policy.chunk_count != count:
                policy.chunk_count = count
            total_chunks += count
        db.commit()
        return total_chunks

    def search_policies(
        self,
        db: Session,
        query: str,
        *,
        industry: str | None = None,
        qualifications: list[str] | None = None,
        building_type: str | None = None,
        category: str | None = None,
        top_k: int = 5,
        runtime_override: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """执行混合检索并返回去重排序后的政策命中与原文条款片段。"""
        policies = db.scalars(
            select(PolicyDocument).where(PolicyDocument.status == "active")
        ).all()
        policy_by_id = {p.id: p for p in policies}
        if not policy_by_id:
            return []

        query_parts = [query.strip()]
        if industry:
            query_parts.append(industry)
        if qualifications:
            query_parts.extend(qualifications)
        if building_type:
            query_parts.append(building_type)
        enriched_query = " ".join(part for part in query_parts if part)

        query_vec = self.embedding.embed_query(enriched_query, runtime_override=runtime_override)
        raw_hits: list[dict[str, Any]] = []
        try:
            raw_hits = self.vector_store.search(query_vec, limit=max(16, top_k * 4))
        except Exception as exc:
            logger.warning("向量库检索异常，回退至数据库条款检索: %s", exc)

        # 若向量库暂未同步或空结果，回退使用数据库全文首段
        if not raw_hits:
            for p in policies:
                raw_hits.append(
                    {
                        "policy_id": p.id,
                        "policy_code": p.policy_code,
                        "title": p.title,
                        "category": p.category,
                        "chunk_index": 0,
                        "content": p.content[:380],
                        "vector_score": 0.45,
                    }
                )

        # 按政策聚合最高分切片，叠加元数据匹配与关键词重叠打分
        best_by_policy: dict[int, dict[str, Any]] = {}
        query_terms = [t for t in re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]+", enriched_query)]

        for hit in raw_hits:
            pid = int(hit["policy_id"])
            policy = policy_by_id.get(pid)
            if policy is None:
                continue
            if category and policy.category != category:
                continue

            # 硬条件：若指定了楼宇类型且政策限制了楼宇类型
            if building_type and policy.applicable_building_types:
                if building_type not in policy.applicable_building_types:
                    continue

            # 行业匹配加权/过滤
            industries = policy.applicable_industries or []
            industry_bonus = 0.0
            if industry:
                if "全行业" in industries:
                    industry_bonus = 0.12
                elif any(industry in item or item in industry for item in industries):
                    industry_bonus = 0.25
                else:
                    # 明确不匹配指定行业时跳过，避免跨业态错配
                    continue

            # 资质匹配加权
            qual_bonus = 0.0
            if qualifications:
                p_quals = policy.applicable_qualifications or []
                matched_q = [q for q in qualifications if q in p_quals]
                if matched_q:
                    qual_bonus = 0.15 + 0.05 * min(len(matched_q), 2)

            # 文本关键词重叠加权
            haystack = f"{policy.title} {hit['content']}"
            kw_matches = sum(1 for term in query_terms if term in haystack)
            kw_bonus = min(0.25, kw_matches * 0.04)

            combined_score = round(min(0.99, max(0.05, float(hit["vector_score"]) * 0.6 + industry_bonus + qual_bonus + kw_bonus)), 4)

            existing = best_by_policy.get(pid)
            if existing is None or combined_score > existing["score"]:
                best_by_policy[pid] = {
                    "policy_id": policy.id,
                    "policy_code": policy.policy_code,
                    "title": policy.title,
                    "category": policy.category,
                    "snippet": hit["content"],
                    "chunk_index": hit["chunk_index"],
                    "score": combined_score,
                    "vector_score": hit["vector_score"],
                    "max_subsidy_amount": policy.max_subsidy_amount,
                    "subsidy_rate": policy.subsidy_rate,
                    "applicable_industries": policy.applicable_industries or [],
                    "applicable_qualifications": policy.applicable_qualifications or [],
                    "applicable_building_types": policy.applicable_building_types or [],
                    "effective_date": str(policy.effective_date),
                    "expiry_date": str(policy.expiry_date),
                }

        ranked = sorted(best_by_policy.values(), key=lambda x: x["score"], reverse=True)
        return ranked[:top_k]
