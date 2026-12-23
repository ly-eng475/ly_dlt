"""JWT 登录、修改密码、生产安全开关与企业账号 RBAC 管理路由。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_rate_limit
from app.core.security import (
    ROLE_LABELS,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    validate_password_strength,
    verify_password,
)
from app.db.models import AuditLog, Tenant, User
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["身份与权限"])


class UserInfo(BaseModel):
    """对外返回的安全用户信息（含激活状态与绑定租户 ID）。"""

    id: int
    username: str
    display_name: str
    role: str
    role_label: str
    department: str
    tenant_id: int | None = None
    is_active: bool = True


class AuthConfigResponse(BaseModel):
    """前端登录页启动前读取的公开认证环境元信息。"""

    app_name: str
    park_name: str
    app_env: str
    dev_role_switch_enabled: bool


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class SwitchRoleRequest(BaseModel):
    role: str


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_\-.]+$")
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=64)
    role: Literal["park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"]
    department: str = Field(default="园区运营中心", max_length=64)
    tenant_id: int | None = None


class UpdateUserRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    role: Literal["park_admin", "leasing_manager", "ops_dispatcher", "tenant_user"] | None = None
    department: str | None = Field(default=None, max_length=64)
    tenant_id: int | None = None
    is_active: bool | None = None


class ResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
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
        tenant_id=user.tenant_id,
        is_active=bool(user.is_active),
    )


def _resolve_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _record_auth_audit(
    db: Session,
    *,
    action_type: str,
    operator_username: str,
    target_ref: str,
    reason: str,
) -> None:
    db.add(
        AuditLog(
            thread_id="auth-admin",
            action_type=action_type,
            risk_level="L2",
            tool_name="auth_management",
            operator_username=operator_username,
            approver_username=operator_username,
            decision="approve",
            reason=reason,
            target_ref=target_ref,
            execution_status="completed",
        )
    )


@router.get("/config", response_model=AuthConfigResponse, summary="获取认证模式公开元信息")
def get_auth_config(request: Request) -> AuthConfigResponse:
    settings = _resolve_settings(request)
    return AuthConfigResponse(
        app_name=settings.app_name,
        park_name=settings.park_name,
        app_env=settings.app_env,
        dev_role_switch_enabled=settings.dev_role_switch_enabled,
    )


@router.get("/accounts", response_model=list[UserInfo], summary="开发环境快捷角色账号列表（生产环境禁用）")
def list_staff_accounts(request: Request, db: Session = Depends(get_db)) -> list[UserInfo]:
    settings = _resolve_settings(request)
    if not settings.dev_role_switch_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="生产环境已关闭快捷角色列表接口，请使用正式账号密码登录",
        )
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id.asc())).all()
    return [_to_user_info(u) for u in users]


@router.post("/login", response_model=TokenResponse, summary="正式账号密码登录（含防爆破限流）")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    settings = _resolve_settings(request)
    client_ip = request.client.host if request.client else "unknown"
    redis_client = getattr(getattr(request.app.state, "tool_context", None), "redis_client", None)
    enforce_rate_limit(
        redis_client,
        bucket_key=f"login:{client_ip}:{payload.username.strip().lower()}",
        limit=settings.rate_limit_login_per_min,
        window_seconds=60,
        error_detail="登录尝试过于频繁，请 1 分钟后再试",
    )

    user = db.scalar(select(User).where(User.username == payload.username.strip(), User.is_active.is_(True)))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误，或账号已被停用",
        )
    token = create_access_token(user, settings)
    return TokenResponse(access_token=token, user=_to_user_info(user))


@router.post("/switch-role", response_model=TokenResponse, summary="开发环境快捷切换角色（生产环境硬禁用）")
def switch_role(
    payload: SwitchRoleRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    settings = _resolve_settings(request)
    if not settings.dev_role_switch_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="生产环境已禁用免密角色切换，请通过 /api/v1/auth/login 使用正式账号密码登录",
        )
    user = db.scalar(select(User).where(User.role == payload.role, User.is_active.is_(True)))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到角色 {payload.role} 对应的账号",
        )
    token = create_access_token(user, settings)
    return TokenResponse(access_token=token, user=_to_user_info(user))


@router.get("/me", response_model=UserInfo, summary="获取当前登录账号信息")
def get_me(current_user: User = Depends(get_current_user)) -> UserInfo:
    return _to_user_info(current_user)


@router.post("/change-password", summary="当前登录用户修改个人密码")
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前原密码不正确")
    validate_password_strength(payload.new_password)
    current_user.password_hash = hash_password(payload.new_password)
    _record_auth_audit(
        db,
        action_type="change_password",
        operator_username=current_user.username,
        target_ref=current_user.username,
        reason="用户自助修改登录密码",
    )
    db.commit()
    return {"ok": True, "message": "密码已更新"}


# ==================== 管理员账号与权限管理（仅 park_admin） ====================


@router.get("/users", response_model=list[UserInfo], summary="查询全部员工与租户账号（仅园区总经理）")
def list_all_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("park_admin")),
) -> list[UserInfo]:
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [_to_user_info(u) for u in users]


@router.post(
    "/users",
    response_model=UserInfo,
    status_code=status.HTTP_201_CREATED,
    summary="新增员工或入驻企业租户账号（仅园区总经理）",
)
def create_user_account(
    payload: CreateUserRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("park_admin")),
) -> UserInfo:
    username = payload.username.strip()
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"账号 {username} 已存在")
    validate_password_strength(payload.password)

    tenant_id = payload.tenant_id
    if payload.role == "tenant_user":
        if tenant_id is None or db.get(Tenant, tenant_id) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="创建入驻企业租户账号必须绑定有效的在园企业（tenant_id）",
            )
    else:
        tenant_id = None

    user = User(
        username=username,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
        role=payload.role,
        department=payload.department.strip(),
        tenant_id=tenant_id,
        is_active=True,
    )
    db.add(user)
    _record_auth_audit(
        db,
        action_type="create_user",
        operator_username=admin.username,
        target_ref=username,
        reason=f"创建账号 {username}（角色：{ROLE_LABELS.get(payload.role, payload.role)}）",
    )
    db.commit()
    db.refresh(user)
    return _to_user_info(user)


@router.patch("/users/{user_id}", response_model=UserInfo, summary="更新账号角色、部门或启停状态（仅园区总经理）")
def update_user_account(
    user_id: int,
    payload: UpdateUserRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("park_admin")),
) -> UserInfo:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标账号不存在")
    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="禁止停用当前登录的管理员账号")

    updates = payload.model_dump(exclude_unset=True)
    if "role" in updates and updates["role"] is not None:
        user.role = updates["role"]
    if "display_name" in updates and updates["display_name"] is not None:
        user.display_name = updates["display_name"].strip()
    if "department" in updates and updates["department"] is not None:
        user.department = updates["department"].strip()
    if "is_active" in updates and updates["is_active"] is not None:
        user.is_active = bool(updates["is_active"])
    if user.role == "tenant_user":
        target_tid = updates.get("tenant_id", user.tenant_id)
        if target_tid is None or db.get(Tenant, target_tid) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="租户角色账号必须绑定有效的在园企业（tenant_id）",
            )
        user.tenant_id = target_tid
    else:
        user.tenant_id = None

    _record_auth_audit(
        db,
        action_type="update_user",
        operator_username=admin.username,
        target_ref=user.username,
        reason=f"更新账号信息：{list(updates.keys())}",
    )
    db.commit()
    db.refresh(user)
    return _to_user_info(user)


@router.post("/users/{user_id}/reset-password", summary="管理员重置指定账号密码（仅园区总经理）")
def reset_user_password(
    user_id: int,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("park_admin")),
) -> dict[str, object]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标账号不存在")
    validate_password_strength(payload.new_password)
    user.password_hash = hash_password(payload.new_password)
    _record_auth_audit(
        db,
        action_type="reset_password",
        operator_username=admin.username,
        target_ref=user.username,
        reason=f"管理员重置 {user.username} 登录密码",
    )
    db.commit()
    return {"ok": True, "username": user.username}
