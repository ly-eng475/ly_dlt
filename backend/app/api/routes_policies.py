"""Policy RAG 知识库管理、文档上传父子切片与 Milvus 双路混合检索路由。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes_park import get_effective_runtime_config
from app.core.config import get_settings
from app.core.security import get_optional_user, require_roles
from app.db.models import PolicyDocument, User
from app.db.session import get_db
from app.services.policy_rag import PolicyRAGService, extract_text_from_upload

router = APIRouter(prefix="/api/v1/policies", tags=["Policy RAG 知识库"])


class PolicySearchRequest(BaseModel):
    query: str = Field(min_length=1)
    industry: str | None = None
    doc_type: str | None = None
    top_k: int = Field(default=4, ge=1, le=12)


def _serialize_policy(p: PolicyDocument) -> dict[str, Any]:
    return {
        "id": p.id,
        "policy_code": p.policy_code,
        "title": p.title,
        "doc_type": p.doc_type,
        "category": p.category,
        "visibility": p.visibility,
        "version": p.version,
        "applicable_industries": p.applicable_industries or [],
        "applicable_qualifications": p.applicable_qualifications or [],
        "applicable_building_types": p.applicable_building_types or [],
        "max_subsidy_amount": p.max_subsidy_amount,
        "subsidy_rate": p.subsidy_rate,
        "effective_date": str(p.effective_date),
        "expiry_date": str(p.expiry_date),
        "status": p.status,
        "source_filename": p.source_filename,
        "content": p.content,
        "parent_chunk_count": p.parent_chunk_count,
        "child_chunk_count": p.child_chunk_count,
    }


@router.get("", summary="查询知识库文档台账（租户角色自动过滤内部文档）")
def list_policies(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
) -> list[dict[str, Any]]:
    stmt = select(PolicyDocument).order_by(PolicyDocument.id.asc())
    if current_user is not None and current_user.role == "tenant_user":
        stmt = stmt.where(PolicyDocument.visibility == "public")
    return [_serialize_policy(r) for r in db.scalars(stmt).all()]


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="上传 MD/TXT/PDF 政策或规范文档并父子分块写入 Milvus 双路集合",
)
async def upload_policy(
    request: Request,
    file: UploadFile = File(...),
    policy_code: str = Form(...),
    title: str = Form(...),
    doc_type: str = Form(default="产业扶持政策"),
    category: str = Form(default="租金补贴"),
    visibility: str = Form(default="public"),
    applicable_industries: str = Form(default="全行业"),
    max_subsidy_amount: float = Form(default=50.0),
    subsidy_rate: float = Form(default=0.20),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> dict[str, Any]:
    filename = file.filename or "policy.md"
    if not filename.lower().endswith((".md", ".txt", ".pdf")):
        raise HTTPException(status_code=400, detail="仅支持上传 .md / .txt / .pdf 格式文档")
    if db.scalar(select(PolicyDocument).where(PolicyDocument.policy_code == policy_code.strip())):
        raise HTTPException(status_code=409, detail=f"文档编号 {policy_code} 已存在")

    raw_bytes = await file.read()
    try:
        content = extract_text_from_upload(filename, raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    inds = [item.strip() for item in applicable_industries.replace("，", ",").split(",") if item.strip()]
    today = date.today()
    policy = PolicyDocument(
        policy_code=policy_code.strip(),
        title=title.strip(),
        doc_type=doc_type.strip(),
        category=category.strip(),
        visibility="internal" if visibility == "internal" else "public",
        version="v2026.1",
        applicable_industries=inds or ["全行业"],
        applicable_qualifications=["高新技术企业"],
        applicable_building_types=["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
        max_subsidy_amount=max_subsidy_amount,
        subsidy_rate=subsidy_rate,
        effective_date=today,
        expiry_date=today + timedelta(days=730),
        status="active",
        source_filename=filename,
        content=content,
    )
    db.add(policy)
    db.flush()

    settings = getattr(request.app.state, "settings", None) or get_settings()
    override = get_effective_runtime_config(settings, db)
    rag: PolicyRAGService = request.app.state.rag_service
    rag.index_policy(db, policy, runtime_override=override)
    db.refresh(policy)
    return _serialize_policy(policy)


@router.post("/search", summary="Policy RAG 在线混合检索（有效期/权限过滤 + Milvus Dense/Sparse + Rerank + 证据质检）")
def search_policies_api(
    payload: PolicySearchRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
) -> dict[str, Any]:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    override = get_effective_runtime_config(settings, db)
    rag: PolicyRAGService = request.app.state.rag_service
    user_role = current_user.role if current_user is not None else "tenant_user"
    return rag.search_policies(
        db,
        payload.query,
        user_role=user_role,
        industry=payload.industry,
        doc_type=payload.doc_type,
        top_k=payload.top_k,
        runtime_override=override,
    )


@router.delete("/{policy_id}", summary="删除政策文档及其 Milvus 双路向量索引")
def delete_policy(
    policy_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin")),
) -> dict[str, Any]:
    policy = db.get(PolicyDocument, policy_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    request.app.state.rag_service.delete_policy(policy.id)
    db.delete(policy)
    db.commit()
    return {"deleted": True, "policy_id": policy_id}
