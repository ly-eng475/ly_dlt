"""产业政策知识库管理、文件上传解析（MD/TXT/PDF）与 Milvus 混合检索路由。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes_park import get_effective_runtime_config
from app.core.config import get_settings
from app.core.security import require_roles
from app.db.models import PolicyDocument, User
from app.db.session import get_db
from app.services.policy_rag import PolicyRAGService, extract_text_from_upload

router = APIRouter(prefix="/api/v1/policies", tags=["产业政策知识库"])


class PolicyOut(BaseModel):
    id: int
    policy_code: str
    title: str
    category: str
    applicable_industries: list[str]
    applicable_qualifications: list[str]
    applicable_building_types: list[str]
    max_subsidy_amount: float
    subsidy_rate: float
    effective_date: date
    expiry_date: date
    status: str
    source_filename: str
    content: str
    chunk_count: int


class PolicySearchRequest(BaseModel):
    query: str = Field(min_length=1)
    industry: str | None = None
    qualifications: list[str] | None = None
    building_type: str | None = None
    category: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


def _serialize_policy(p: PolicyDocument) -> PolicyOut:
    return PolicyOut(
        id=p.id,
        policy_code=p.policy_code,
        title=p.title,
        category=p.category,
        applicable_industries=p.applicable_industries or [],
        applicable_qualifications=p.applicable_qualifications or [],
        applicable_building_types=p.applicable_building_types or [],
        max_subsidy_amount=p.max_subsidy_amount,
        subsidy_rate=p.subsidy_rate,
        effective_date=p.effective_date,
        expiry_date=p.expiry_date,
        status=p.status,
        source_filename=p.source_filename,
        content=p.content,
        chunk_count=p.chunk_count,
    )


def _get_rag(request: Request) -> PolicyRAGService:
    return request.app.state.rag_service


@router.get("", response_model=list[PolicyOut], summary="查询产业政策列表")
def list_policies(db: Session = Depends(get_db)) -> list[PolicyOut]:
    rows = db.scalars(select(PolicyDocument).order_by(PolicyDocument.id.desc())).all()
    return [_serialize_policy(r) for r in rows]


@router.get("/{policy_id}", response_model=PolicyOut, summary="查询单份产业政策详情")
def get_policy(policy_id: int, db: Session = Depends(get_db)) -> PolicyOut:
    policy = db.get(PolicyDocument, policy_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="政策文档不存在")
    return _serialize_policy(policy)


@router.post(
    "/upload",
    response_model=PolicyOut,
    status_code=status.HTTP_201_CREATED,
    summary="上传 MD/TXT/PDF 政策文档并切片入库 Milvus",
)
async def upload_policy(
    request: Request,
    file: UploadFile = File(...),
    policy_code: str = Form(...),
    title: str = Form(...),
    category: str = Form(default="租金补贴"),
    applicable_industries: str = Form(default="全行业"),
    applicable_qualifications: str = Form(default="高新技术企业"),
    applicable_building_types: str = Form(default="研发办公,智能制造厂房,独栋总部"),
    max_subsidy_amount: float = Form(default=50.0),
    subsidy_rate: float = Form(default=0.20),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "leasing_manager", "service_specialist")),
) -> PolicyOut:
    filename = file.filename or "policy.txt"
    if not filename.lower().endswith((".md", ".txt", ".pdf")):
        raise HTTPException(status_code=400, detail="仅支持上传 .md / .txt / .pdf 格式政策文档")

    existing = db.scalar(select(PolicyDocument).where(PolicyDocument.policy_code == policy_code.strip()))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"政策编号 {policy_code} 已存在")

    raw_bytes = await file.read()
    try:
        content = extract_text_from_upload(filename, raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _split_csv(raw: str) -> list[str]:
        return [item.strip() for item in raw.replace("，", ",").split(",") if item.strip()]

    today = date.today()
    policy = PolicyDocument(
        policy_code=policy_code.strip(),
        title=title.strip(),
        category=category.strip(),
        applicable_industries=_split_csv(applicable_industries),
        applicable_qualifications=_split_csv(applicable_qualifications),
        applicable_building_types=_split_csv(applicable_building_types),
        max_subsidy_amount=max_subsidy_amount,
        subsidy_rate=subsidy_rate,
        effective_date=today,
        expiry_date=today + timedelta(days=730),
        status="active",
        source_filename=filename,
        content=content,
        chunk_count=0,
    )
    db.add(policy)
    db.flush()

    settings = getattr(request.app.state, "settings", None) or get_settings()
    override = get_effective_runtime_config(settings, db)
    rag = _get_rag(request)
    policy.chunk_count = rag.index_policy(policy, runtime_override=override)
    db.commit()
    db.refresh(policy)
    return _serialize_policy(policy)


@router.post("/search", summary="产业政策混合语义检索（Milvus + 标量过滤）")
def search_policies_api(
    payload: PolicySearchRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    override = get_effective_runtime_config(settings, db)
    rag = _get_rag(request)
    hits = rag.search_policies(
        db,
        payload.query,
        industry=payload.industry,
        qualifications=payload.qualifications,
        building_type=payload.building_type,
        category=payload.category,
        top_k=payload.top_k,
        runtime_override=override,
    )
    return {"query": payload.query, "count": len(hits), "hits": hits}


@router.delete("/{policy_id}", summary="删除政策文档及向量索引")
def delete_policy(
    policy_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    policy = db.get(PolicyDocument, policy_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="政策文档不存在")
    _get_rag(request).delete_policy(policy.id)
    db.delete(policy)
    db.commit()
    return {"deleted": True, "policy_id": policy_id}
