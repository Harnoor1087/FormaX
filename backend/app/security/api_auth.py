import secrets
from dataclasses import dataclass
from typing import FrozenSet, Literal, Optional, cast

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..config import settings
from ..storage.token_store import token_store
from ..storage.user_store import user_store
from .rbac import Permission, Role, normalize_role, permissions_for_role
from .token_rate_limiter import token_rate_limiter

ApiRole = Literal["operator", "reviewer", "admin"]
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    role: Role
    permissions: FrozenSet[str]
    auth_type: Literal["session", "token", "static_token"]
    user_id: Optional[str] = None
    username: Optional[str] = None
    display_name: Optional[str] = None
    token_id: Optional[str] = None

    def has_permission(self, permission: Permission) -> bool:
        return permission.value in self.permissions


def _has_any_auth_configured() -> bool:
    return bool(
        settings.OPERATOR_API_TOKEN
        or settings.REVIEWER_API_TOKEN
        or settings.ADMIN_API_TOKEN
        or user_store.has_users()
        or token_store.has_active_tokens()
    )


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
) -> AuthContext:
    client_ip = request.client.host if request and request.client else "unknown"

    if token_rate_limiter.is_locked_out(client_ip):
        remaining = token_rate_limiter.get_lockout_remaining(client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed authentication attempts. Try again in {remaining} seconds.",
            headers={"Retry-After": str(remaining)},
        )

    if not _has_any_auth_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured. Claim an admin account or configure API tokens.",
        )

    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A bearer access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials.strip()

    if token.startswith("fxs_"):
        session = user_store.validate_session(token)
        if session:
            token_rate_limiter.record_attempt(client_ip, success=True)
            role = normalize_role(session["role"])
            return AuthContext(
                role=role,
                permissions=frozenset(permissions_for_role(role)),
                auth_type="session",
                user_id=session["user_id"],
                username=session["username"],
                display_name=session["display_name"],
            )

    token_data = token_store.validate_token(token)
    if token_data:
        token_rate_limiter.record_attempt(client_ip, success=True)
        endpoint = request.url.path if request else "unknown"
        token_store.record_token_usage(token_data["token_id"], endpoint, client_ip)
        role = normalize_role(token_data["role"])
        return AuthContext(
            role=role,
            permissions=frozenset(permissions_for_role(role)),
            auth_type="token",
            display_name=token_data["token_name"],
            token_id=token_data["token_id"],
        )

    static_candidates = (
        (settings.OPERATOR_API_TOKEN, Role.OPERATOR, "Static Operator"),
        (settings.REVIEWER_API_TOKEN, Role.REVIEWER, "Static Reviewer"),
        (settings.ADMIN_API_TOKEN, Role.ADMIN, "Static Admin"),
    )
    for expected_token, role, label in static_candidates:
        if expected_token and secrets.compare_digest(token, expected_token):
            token_rate_limiter.record_attempt(client_ip, success=True)
            return AuthContext(
                role=role,
                permissions=frozenset(permissions_for_role(role)),
                auth_type="static_token",
                display_name=label,
            )

    token_rate_limiter.record_attempt(client_ip, success=False)
    attempts_remaining = token_rate_limiter.get_attempts_remaining(client_ip)
    detail = "The bearer access token is invalid."
    if attempts_remaining > 0:
        detail += f" {attempts_remaining} attempts remaining before temporary lockout."
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_permission(permission: Permission):
    def dependency(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if not auth.has_permission(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account or token does not have permission for this action.",
            )
        return auth

    return dependency


def require_roles(*allowed_roles: ApiRole):
    allowed: FrozenSet[str] = frozenset(allowed_roles)

    def dependency(
        auth: AuthContext = Depends(get_auth_context),
    ) -> tuple[ApiRole, Optional[str]]:
        if auth.role.value not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This access token does not have permission for this action.",
            )
        return cast(ApiRole, auth.role.value), auth.token_id

    return dependency
