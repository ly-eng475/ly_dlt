"""Policy RAG 知识库引擎（离线 Parent-Child 父子分块 + Milvus Dense/Sparse WeightedRanker + Rerank + 证据质检）。"""

from __future__ import annotations

import io
import logging
import math
import re
from datetime import date
from typing import Any, Protocol

from pypdf import PdfReader
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import PolicyDocument, PolicyParentChunk
from app.services.embeddings import EmbeddingService, RerankerService

logger = logging.getLogger(__name__)

_QUERY_SYNONYMS: dict[str, list[str]] = {
    "科技企业": ["人工智能", "软件信息", "高新技术企业", "专精特新"],
    "补贴": ["租金补贴", "研发资助", "人才奖励", "扶持"],
    "空调": ["中央空调", "风机盘管", "暖通空调", "物业维保"],
    "报修": ["物业维保", "故障报修", "维保范围"],
    "厂房": ["智能制造厂房", "轻型研发中试", "B2"],
    "底价": ["内部招商底价", "阶梯折扣", "授权矩阵"],
}


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> str:
    """从上传的 MD / TXT / PDF / DOCX 文档提取结构化纯文本（保留 Word 标题与表格）。"""
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
        if not text:
            raise ValueError("PDF 文件未能提取到有效文本内容")
        return text

    if lower.endswith(".docx"):
        from docx import Document

        doc = Document(io.BytesIO(raw_bytes))
        blocks: list[str] = []
        for para in doc.paragraphs:
            content = para.text.strip()
            if not content:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if "heading 1" in style_name or "标题 1" in style_name:
                blocks.append(f"# {content}")
            elif "heading 2" in style_name or "标题 2" in style_name:
                blocks.append(f"## {content}")
            elif "heading" in style_name or "标题" in style_name:
                blocks.append(f"### {content}")
            else:
                blocks.append(content)
        for table in doc.tables:
            rows_txt: list[str] = []
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    rows_txt.append(" | ".join(cells))
            if rows_txt:
                blocks.append("\n".join(rows_txt))
        text = "\n\n".join(blocks).strip()
        if not text:
            raise ValueError("Word (.docx) 文档未能提取到有效文本内容")
        return text

    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            text = raw_bytes.decode(encoding).strip()
            if text:
                return text
        except UnicodeDecodeError:
            continue
    raise ValueError("无法解码上传文档，请确认文件为 UTF-8 / GBK 文本、Word (.docx) 或标准 PDF")


def split_parent_child_chunks(
    text: str,
    *,
    parent_size: int = 520,
    child_size: int = 180,
    child_overlap: int = 35,
) -> list[dict[str, Any]]:
    """执行 Parent-Child 父子分块：父块按章节保留完整上下文，子块切小以提高检索精度。"""
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []

    raw_sections = re.split(r"(?=^#{1,3}\s+)", normalized, flags=re.MULTILINE)
    parents: list[dict[str, Any]] = []
    for sec in raw_sections:
        sec = sec.strip()
        if not sec:
            continue
        lines = sec.split("\n", 1)
        if lines[0].startswith("#"):
            section_title = lines[0].lstrip("#").strip()
        else:
            section_title = "正文条款"

        if len(sec) <= parent_size:
            parent_texts = [sec]
        else:
            paras = [p.strip() for p in re.split(r"\n\s*\n", sec) if p.strip()]
            parent_texts = []
            buf = ""
            for p in paras:
                cand = f"{buf}\n\n{p}".strip() if buf else p
                if len(cand) <= parent_size:
                    buf = cand
                else:
                    if buf:
                        parent_texts.append(buf)
                    buf = p
            if buf:
                parent_texts.append(buf)

        for p_text in parent_texts:
            children: list[str] = []
            if len(p_text) <= child_size:
                children.append(p_text)
            else:
                start = 0
                step = max(1, child_size - child_overlap)
                while start < len(p_text):
                    piece = p_text[start : start + child_size].strip()
                    if piece:
                        prefix = f"【{section_title}】" if section_title not in piece else ""
                        children.append(f"{prefix}{piece}")
                    start += step
            parents.append(
                {
                    "section_title": section_title,
                    "parent_content": p_text,
                    "children": children,
                }
            )
    return parents


def rewrite_policy_query(query: str) -> str:
    """Query 改写与专业术语扩展，增强复杂政策/规范问答召回率。"""
    additions: list[str] = []
    for key, synonyms in _QUERY_SYNONYMS.items():
        if key in query:
            for syn in synonyms:
                if syn not in query and syn not in additions:
                    additions.append(syn)
    if not additions:
        return query.strip()
    return f"{query.strip()} {' '.join(additions[:6])}"


def _date_to_int(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


class HybridPolicyVectorStore(Protocol):
    """支持 Dense + Sparse 双路检索与元数据预过滤的向量存储抽象。"""

    def ensure_collection(self) -> None: ...

    def upsert_policy_chunks(self, policy_id: int, records: list[dict[str, Any]]) -> None: ...

    def delete_policy_chunks(self, policy_id: int) -> None: ...

    def hybrid_search(
        self,
        dense_vector: list[float],
        sparse_vector: dict[int, float],
        *,
        today_int: int,
        allow_internal: bool,
        doc_type: str | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]: ...


class InMemoryHybridVectorStore:
    """进程内 Dense Cosine + Sparse IP + WeightedRanker(0.6, 0.4) 存储（用于高速隔离测试）。"""

    def __init__(self) -> None:
        self._records: dict[int, dict[str, Any]] = {}

    def ensure_collection(self) -> None:
        return None

    def upsert_policy_chunks(self, policy_id: int, records: list[dict[str, Any]]) -> None:
        self.delete_policy_chunks(policy_id)
        for rec in records:
            self._records[int(rec["chunk_id"])] = dict(rec)

    def delete_policy_chunks(self, policy_id: int) -> None:
        to_del = [cid for cid, rec in self._records.items() if rec["policy_id"] == policy_id]
        for cid in to_del:
            self._records.pop(cid, None)

    def hybrid_search(
        self,
        dense_vector: list[float],
        sparse_vector: dict[int, float],
        *,
        today_int: int,
        allow_internal: bool,
        doc_type: str | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        q_norm = math.sqrt(sum(v * v for v in dense_vector)) or 1.0
        scored: list[tuple[float, float, float, dict[str, Any]]] = []
        for rec in self._records.values():
            # 先按有效期与权限做硬过滤
            if rec["status"] != "active" or int(rec["expiry_date_int"]) < today_int:
                continue
            if not allow_internal and rec["visibility"] != "public":
                continue
            if doc_type and rec["doc_type"] != doc_type:
                continue

            d_vec = rec["dense_vector"]
            d_norm = math.sqrt(sum(v * v for v in d_vec)) or 1.0
            dense_score = max(0.0, sum(a * b for a, b in zip(dense_vector, d_vec)) / (q_norm * d_norm))

            s_vec: dict[int, float] = rec["sparse_vector"]
            sparse_score = sum(w * s_vec.get(tid, 0.0) for tid, w in sparse_vector.items())
            hybrid_score = 0.6 * dense_score + 0.4 * min(1.0, sparse_score)
            scored.append((hybrid_score, dense_score, sparse_score, rec))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "policy_id": rec["policy_id"],
                "parent_chunk_id": rec["parent_chunk_id"],
                "policy_code": rec["policy_code"],
                "title": rec["title"],
                "doc_type": rec["doc_type"],
                "visibility": rec["visibility"],
                "snippet": rec["content"],
                "dense_score": round(d_sc, 4),
                "sparse_score": round(s_sc, 4),
                "hybrid_score": round(h_sc, 4),
            }
            for h_sc, d_sc, s_sc, rec in scored[:limit]
        ]


class MilvusHybridVectorStore:
    """真实 Milvus v2.4+ Dense (FLOAT_VECTOR) + Sparse (SPARSE_FLOAT_VECTOR) + WeightedRanker 双路混合存储。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.collection_name = settings.milvus_collection
        self.dim = settings.embedding_dim
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            from pymilvus import MilvusClient

            uri = f"http://{self.settings.milvus_host}:{self.settings.milvus_port}"
            self._client = MilvusClient(uri=uri, timeout=6.0)
        return self._client

    def ensure_collection(self) -> None:
        from pymilvus import DataType

        client = self._get_client()
        if client.has_collection(self.collection_name):
            # 确认集合包含双路字段，否则重建兼容新版 schema
            desc = client.describe_collection(self.collection_name)
            field_names = {f["name"] for f in desc.get("fields", [])}
            if {"dense_vector", "sparse_vector", "expiry_date_int", "visibility"}.issubset(field_names):
                client.load_collection(self.collection_name)
                return
            client.drop_collection(self.collection_name)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=True)
        schema.add_field(field_name="chunk_id", datatype=DataType.INT64, is_primary=True)
        schema.add_field(field_name="policy_id", datatype=DataType.INT64)
        schema.add_field(field_name="parent_chunk_id", datatype=DataType.INT64)
        schema.add_field(field_name="policy_code", datatype=DataType.VARCHAR, max_length=64)
        schema.add_field(field_name="title", datatype=DataType.VARCHAR, max_length=256)
        schema.add_field(field_name="doc_type", datatype=DataType.VARCHAR, max_length=64)
        schema.add_field(field_name="visibility", datatype=DataType.VARCHAR, max_length=32)
        schema.add_field(field_name="status", datatype=DataType.VARCHAR, max_length=32)
        schema.add_field(field_name="expiry_date_int", datatype=DataType.INT64)
        schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=2048)
        schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=self.dim)
        schema.add_field(field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR)

        index_params = client.prepare_index_params()
        index_params.add_index(field_name="dense_vector", index_type="FLAT", metric_type="COSINE")
        index_params.add_index(
            field_name="sparse_vector",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
            params={"drop_ratio_build": 0.0},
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
                "parent_chunk_id": int(r["parent_chunk_id"]),
                "policy_code": str(r["policy_code"])[:64],
                "title": str(r["title"])[:256],
                "doc_type": str(r["doc_type"])[:64],
                "visibility": str(r["visibility"])[:32],
                "status": str(r["status"])[:32],
                "expiry_date_int": int(r["expiry_date_int"]),
                "content": str(r["content"])[:2000],
                "dense_vector": [float(v) for v in r["dense_vector"]],
                "sparse_vector": {int(k): float(v) for k, v in r["sparse_vector"].items()},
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

    def hybrid_search(
        self,
        dense_vector: list[float],
        sparse_vector: dict[int, float],
        *,
        today_int: int,
        allow_internal: bool,
        doc_type: str | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        from pymilvus import AnnSearchRequest, WeightedRanker

        self.ensure_collection()
        client = self._get_client()

        expr_parts = ['status == "active"', f"expiry_date_int >= {int(today_int)}"]
        if not allow_internal:
            expr_parts.append('visibility == "public"')
        if doc_type:
            safe_doc_type = doc_type.replace('"', "")
            expr_parts.append(f'doc_type == "{safe_doc_type}"')
        expr = " and ".join(expr_parts)

        dense_req = AnnSearchRequest(
            data=[[float(v) for v in dense_vector]],
            anns_field="dense_vector",
            param={"metric_type": "COSINE"},
            limit=limit,
            expr=expr,
        )
        sparse_req = AnnSearchRequest(
            data=[{int(k): float(v) for k, v in sparse_vector.items()}],
            anns_field="sparse_vector",
            param={"metric_type": "IP", "params": {"drop_ratio_search": 0.0}},
            limit=limit,
            expr=expr,
        )
        results = client.hybrid_search(
            collection_name=self.collection_name,
            reqs=[dense_req, sparse_req],
            ranker=WeightedRanker(0.6, 0.4),
            limit=limit,
            output_fields=[
                "policy_id",
                "parent_chunk_id",
                "policy_code",
                "title",
                "doc_type",
                "visibility",
                "content",
            ],
        )
        if not results:
            return []
        hits: list[dict[str, Any]] = []
        for item in results[0]:
            entity = item.get("entity", {})
            score = float(item.get("distance", 0.0))
            hits.append(
                {
                    "policy_id": int(entity.get("policy_id", 0)),
                    "parent_chunk_id": int(entity.get("parent_chunk_id", 0)),
                    "policy_code": str(entity.get("policy_code", "")),
                    "title": str(entity.get("title", "")),
                    "doc_type": str(entity.get("doc_type", "")),
                    "visibility": str(entity.get("visibility", "public")),
                    "snippet": str(entity.get("content", "")),
                    "hybrid_score": round(score, 4),
                }
            )
        return hits


class PolicyRAGService:
    """园区智营罗盘 Policy RAG 服务：父子分块、有效期/权限预过滤、Dense+Sparse WeightedRanker、Rerank 与证据质检。"""

    def __init__(
        self,
        settings: Settings,
        vector_store: HybridPolicyVectorStore | None = None,
    ) -> None:
        self.settings = settings
        self.embedding = EmbeddingService(settings)
        self.reranker = RerankerService(settings)
        self.vector_store: HybridPolicyVectorStore = vector_store or MilvusHybridVectorStore(settings)

    def index_policy(
        self,
        db: Session,
        policy: PolicyDocument,
        *,
        runtime_override: dict[str, str] | None = None,
    ) -> tuple[int, int]:
        """对单份文档执行父子分块：父块写 PG，子块双路向量化写 Milvus。"""
        db.execute(delete(PolicyParentChunk).where(PolicyParentChunk.policy_id == policy.id))
        db.flush()

        blocks = split_parent_child_chunks(policy.content)
        if not blocks:
            return 0, 0

        child_texts: list[str] = []
        child_meta: list[dict[str, Any]] = []
        expiry_int = _date_to_int(policy.expiry_date)

        child_seq = 0
        for p_idx, block in enumerate(blocks):
            parent_row = PolicyParentChunk(
                policy_id=policy.id,
                parent_index=p_idx,
                section_title=block["section_title"],
                content=block["parent_content"],
            )
            db.add(parent_row)
            db.flush()
            for child_text in block["children"]:
                child_texts.append(child_text)
                child_meta.append(
                    {
                        "chunk_id": policy.id * 10_000 + child_seq,
                        "policy_id": policy.id,
                        "parent_chunk_id": parent_row.id,
                        "policy_code": policy.policy_code,
                        "title": policy.title,
                        "doc_type": policy.doc_type,
                        "visibility": policy.visibility,
                        "status": policy.status,
                        "expiry_date_int": expiry_int,
                        "content": child_text,
                    }
                )
                child_seq += 1

        dense_vecs = self.embedding.embed_dense(child_texts, runtime_override=runtime_override)
        sparse_vecs = self.embedding.embed_sparse(child_texts)
        records = [
            {**meta, "dense_vector": d_vec, "sparse_vector": s_vec}
            for meta, d_vec, s_vec in zip(child_meta, dense_vecs, sparse_vecs)
        ]
        self.vector_store.upsert_policy_chunks(policy.id, records)
        policy.parent_chunk_count = len(blocks)
        policy.child_chunk_count = len(records)
        db.commit()
        return len(blocks), len(records)

    def delete_policy(self, policy_id: int) -> None:
        self.vector_store.delete_policy_chunks(policy_id)

    def sync_all_policies(self, db: Session) -> dict[str, int]:
        """启动时同步所有政策（含过期对照与内部资料）至父块表与 Milvus 双路集合。"""
        policies = db.scalars(select(PolicyDocument).order_by(PolicyDocument.id.asc())).all()
        total_parents = 0
        total_children = 0
        for policy in policies:
            p_cnt, c_cnt = self.index_policy(db, policy)
            total_parents += p_cnt
            total_children += c_cnt
        return {"policies": len(policies), "parent_chunks": total_parents, "child_chunks": total_children}

    def search_policies(
        self,
        db: Session,
        query: str,
        *,
        user_role: str = "park_admin",
        industry: str | None = None,
        doc_type: str | None = None,
        top_k: int = 4,
        runtime_override: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """执行完整 Policy RAG 在线检索链路并返回带父块出处与证据质检的结果。"""
        today = date.today()
        today_int = _date_to_int(today)
        allow_internal = user_role in ("park_admin", "leasing_manager")

        rewritten_query = rewrite_policy_query(query)
        enriched_query = f"{rewritten_query} {industry or ''}".strip()
        dense_vec = self.embedding.embed_dense([enriched_query], runtime_override=runtime_override)[0]
        sparse_vec = self.embedding.embed_sparse([enriched_query])[0]

        raw_hits = self.vector_store.hybrid_search(
            dense_vec,
            sparse_vec,
            today_int=today_int,
            allow_internal=allow_internal,
            doc_type=doc_type,
            limit=max(12, top_k * 3),
        )

        # 加载有效政策元数据与父块原文，还原父块上下文并二次校验有效期与权限
        policy_ids = list({int(h["policy_id"]) for h in raw_hits})
        parent_ids = list({int(h["parent_chunk_id"]) for h in raw_hits if h.get("parent_chunk_id")})

        policies_map = (
            {
                p.id: p
                for p in db.scalars(
                    select(PolicyDocument).where(PolicyDocument.id.in_(policy_ids))
                ).all()
            }
            if policy_ids
            else {}
        )
        parents_map = (
            {
                pc.id: pc
                for pc in db.scalars(
                    select(PolicyParentChunk).where(PolicyParentChunk.id.in_(parent_ids))
                ).all()
            }
            if parent_ids
            else {}
        )

        # 按 parent_chunk_id 去重并附加父块上下文
        dedup_candidates: dict[int, dict[str, Any]] = {}
        for hit in raw_hits:
            pol = policies_map.get(int(hit["policy_id"]))
            if pol is None or pol.status != "active" or pol.expiry_date < today:
                continue
            if not allow_internal and pol.visibility != "public":
                continue
            if industry:
                inds = pol.applicable_industries or []
                if inds and "全行业" not in inds and not any(industry in item or item in industry for item in inds):
                    continue

            parent_id = int(hit.get("parent_chunk_id", 0))
            parent_obj = parents_map.get(parent_id)
            parent_content = parent_obj.content if parent_obj else hit["snippet"]
            section_title = parent_obj.section_title if parent_obj else "政策正文"

            key = parent_id or pol.id
            if key not in dedup_candidates or float(hit["hybrid_score"]) > float(
                dedup_candidates[key]["hybrid_score"]
            ):
                dedup_candidates[key] = {
                    "policy_id": pol.id,
                    "policy_code": pol.policy_code,
                    "title": pol.title,
                    "doc_type": pol.doc_type,
                    "category": pol.category,
                    "visibility": pol.visibility,
                    "version": pol.version,
                    "section_title": section_title,
                    "snippet": hit["snippet"],
                    "parent_content": parent_content,
                    "hybrid_score": float(hit["hybrid_score"]),
                    "max_subsidy_amount": pol.max_subsidy_amount,
                    "subsidy_rate": pol.subsidy_rate,
                    "effective_date": str(pol.effective_date),
                    "expiry_date": str(pol.expiry_date),
                    "citation": f"《{pol.title}》（{pol.policy_code} / {pol.version} · {section_title}）",
                }

        reranked = self.reranker.rerank(
            enriched_query,
            list(dedup_candidates.values()),
            runtime_override=runtime_override,
        )
        threshold = float(self.settings.rag_confidence_threshold)
        qualified = [c for c in reranked if float(c.get("rerank_score", 0.0)) >= threshold][:top_k]

        if not qualified:
            return {
                "query": query,
                "rewritten_query": rewritten_query,
                "evidence_sufficient": False,
                "confidence_threshold": threshold,
                "top_score": float(reranked[0]["rerank_score"]) if reranked else 0.0,
                "fallback_notice": (
                    "当前有效政策与服务规范知识库中未检索到足够依据（已自动过滤过期废止文档及无权查看的内部资料）。"
                    "为避免误导，系统不作主观臆测，建议转接园区人工企服专员进一步核实。"
                ),
                "hits": [],
            }

        return {
            "query": query,
            "rewritten_query": rewritten_query,
            "evidence_sufficient": True,
            "confidence_threshold": threshold,
            "top_score": float(qualified[0]["rerank_score"]),
            "disclaimer": "以上内容均基于园区现行有效政策与规范原文整理，最终补贴资格以管委会正式审批公示为准。",
            "hits": qualified,
        }
