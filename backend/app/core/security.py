"""PBKDF2 密码哈希、JWT 签发校验与 ParkOps Agent 四角色 RBAC 硬鉴权依赖。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_db

STAFF_ROLES: tuple[str, ...] = (
    "park_admin",
    "leasing_manager",
    "ops_dispatcher",
)

ROLE_LABELS: dict[str, str] = {
    "park_admin": "园区总经理",
    "leasing_manager": "招商经理",
    "ops_dispatcher": "物业企服调度员",
}

_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str, salt: str | None = None) -> str:
    """使用 PBKDF2-HMAC-SHA256 生成带随机盐的密码哈希。"""
    salt_hex = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        100_000,
    ).hex()
    return f"pbkdf2_sha256${salt_hex}${derived}"


def verify_password(password: str, stored_hash: str) -> bool:
    """常量时间比对明文密码与存储哈希。"""
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    expected = hash_password(password, salt=parts[1])
    return hmac.compare_digest(expected, stored_hash)


def validate_password_strength(password: str) -> None:
    """校验企业级密码复杂度：至少 8 位且同时包含字母与数字。"""
    if len(password) < 8 or not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="密码至少 8 位，且须同时包含英文字母与数字",
        )


def get_user_from_token(token: str, settings: Settings, db: Session) -> User:
    """直接从 JWT 字符串解析并验证激活用户（供 SSE、FastMCP 中间件与常规接口复用）。"""
    payload = decode_access_token(token, settings)
    username = payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌中缺少用户标识",
        )
    user = db.scalar(select(User).where(User.username == username, User.is_active.is_(True)))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号不存在或已停用",
        )
    if user.role not in STAFF_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="本系统仅限园区内部运营工作人员使用",
        )
    return user


def _resolve_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def create_access_token(user: User, settings: Settings) -> str:
    """签发包含用户身份、RBAC 角色与租户绑定 ID 的 JWT 访问令牌。"""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user.username,
        "uid": user.id,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "display_name": user.display_name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """校验并解码 JWT 令牌，过期或签名异常时抛出 401。"""
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录令牌已过期，请重新登录",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的登录令牌",
        ) from exc


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """从 Bearer Token 解析并返回当前激活的账号（服务端硬鉴权）。"""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少身份认证令牌",
        )
    settings = _resolve_settings(request)
    return get_user_from_token(credentials.credentials, settings, db)


def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """允许匿名探测或带令牌解析用户，若带无效令牌仍严格拒绝。"""
    if credentials is None or not credentials.credentials:
        return None
    return get_current_user(request, credentials, db)


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """构建基于角色的权限校验依赖。"""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            allowed_labels = " / ".join(ROLE_LABELS.get(r, r) for r in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"当前角色【{ROLE_LABELS.get(current_user.role, current_user.role)}】无此操作权限，需要角色：{allowed_labels}",
            )
        return current_user

    return _checker
