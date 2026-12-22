"""JWT 登录、当前身份查询与工作角色快速切换路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import (
    ROLE_LABELS,
    create_access_token,
    get_current_user,
    verify_password,
)
from app.db.models import User
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["身份与权限"])


class UserInfo(BaseModel):
    """对外返回的安全用户信息（不含密码哈希）。"""

    id: int
    username: str
    display_name: str
    role: str
    role_label: str
    department: str


class LoginRequest(BaseModel):
    """账号密码登录入参。"""

    username: str
    password: str


class SwitchRoleRequest(BaseModel):
    """工作台顶栏快捷切换角色入参。"""

    role: str


class TokenResponse(BaseModel):
    """签发 JWT 令牌的统一响应。"""

    access_token: str
    token_type: str = "bearer"
    user: UserInfo


def _to_user_info(user: User) -> UserInfo:
    return UserInfo(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        role_label=ROLE_LABELS.get(user.role, user.role),
        department=user.department,
    )


def _resolve_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/accounts", response_model=list[UserInfo], summary="获取园区工作角色列表")
def list_staff_accounts(db: Session = Depends(get_db)) -> list[UserInfo]:
    """返回园区 4 类核心工作角色账号，供工作台登录与角色切换使用。"""
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id.asc())).all()
    return [_to_user_info(u) for u in users]


@router.post("/login", response_model=TokenResponse, summary="账号密码登录")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """校验用户名与密码并签发 JWT 访问令牌。"""
    user = db.scalar(select(User).where(User.username == payload.username, User.is_active.is_(True)))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )
    settings = _resolve_settings(request)
    token = create_access_token(user, settings)
    return TokenResponse(access_token=token, user=_to_user_info(user))


@router.post("/switch-role", response_model=TokenResponse, summary="快速切换工作角色")
def switch_role(
    payload: SwitchRoleRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """切换当前工作台操作角色并签发对应角色的真实 JWT 令牌。"""
    user = db.scalar(select(User).where(User.role == payload.role, User.is_active.is_(True)))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到角色 {payload.role} 对应的工作人员账号",
        )
    settings = _resolve_settings(request)
    token = create_access_token(user, settings)
    return TokenResponse(access_token=token, user=_to_user_info(user))


@router.get("/me", response_model=UserInfo, summary="获取当前登录用户信息")
def get_me(current_user: User = Depends(get_current_user)) -> UserInfo:
    """返回当前 JWT 令牌对应的工作人员详情。"""
    return _to_user_info(current_user)
