from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..config import settings
from ..security.api_auth import AuthContext, get_auth_context, require_permission
from ..security.rbac import Permission, permissions_for_role
from ..security.token_rate_limiter import token_rate_limiter
from ..storage.user_store import user_store

router = APIRouter(tags=["Authentication & Users"])


class BootstrapAdminRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=40)
    display_name: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=60)
    password: str = Field(..., min_length=1, max_length=128)


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=40)
    display_name: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(..., description="operator, reviewer, or admin")


class UpdateUserRequest(BaseModel):
    display_name: Optional[str] = Field(None, min_length=1, max_length=80)
    role: Optional[str] = Field(None, description="operator, reviewer, or admin")
    is_active: Optional[bool] = None
    password: Optional[str] = Field(None, min_length=8, max_length=128)


@router.get("/v1/auth/bootstrap-status")
def get_bootstrap_status():
    has_users = user_store.has_users()
    static_configured = bool(
        settings.OPERATOR_API_TOKEN
        or settings.REVIEWER_API_TOKEN
        or settings.ADMIN_API_TOKEN
    )
    return {
        "bootstrap_required": not has_users,
        "has_users": has_users,
        "static_tokens_configured": static_configured,
    }


@router.post("/v1/auth/bootstrap-admin", status_code=status.HTTP_201_CREATED)
def bootstrap_initial_admin(payload: BootstrapAdminRequest, raw_req: Request):
    client_ip = raw_req.client.host if raw_req.client else "unknown"
    if token_rate_limiter.is_locked_out(client_ip):
        remaining = token_rate_limiter.get_lockout_remaining(client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many authentication attempts. Try again in {remaining} seconds.",
            headers={"Retry-After": str(remaining)},
        )

    try:
        user = user_store.bootstrap_admin(
            username=payload.username,
            display_name=payload.display_name,
            password=payload.password,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    access_token, public_user = user_store.create_session(user["user_id"])
    return {
        "access_token": access_token,
        "user": public_user,
        "permissions": permissions_for_role(public_user["role"]),
    }


@router.post("/v1/auth/login")
def login_with_password(payload: LoginRequest, raw_req: Request):
    client_ip = raw_req.client.host if raw_req.client else "unknown"
    if token_rate_limiter.is_locked_out(client_ip):
        remaining = token_rate_limiter.get_lockout_remaining(client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed authentication attempts. Try again in {remaining} seconds.",
            headers={"Retry-After": str(remaining)},
        )

    user = user_store.authenticate(payload.username, payload.password)
    if user is None:
        token_rate_limiter.record_attempt(client_ip, success=False)
        remaining = token_rate_limiter.get_attempts_remaining(client_ip)
        detail = "Invalid username or password."
        if remaining > 0:
            detail += f" {remaining} attempts remaining before temporary lockout."
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_rate_limiter.record_attempt(client_ip, success=True)
    access_token, public_user = user_store.create_session(user["user_id"])
    return {
        "access_token": access_token,
        "user": public_user,
        "permissions": permissions_for_role(public_user["role"]),
    }


@router.post("/v1/auth/logout")
def logout_current_session(raw_req: Request):
    auth_header = raw_req.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
        if raw_token.startswith("fxs_"):
            user_store.revoke_session_by_token(raw_token)
    return {"status": "signed_out"}


@router.get("/v1/auth/session")
def get_current_session(auth: AuthContext = Depends(get_auth_context)):
    return {
        "role": auth.role.value,
        "user_id": auth.user_id,
        "username": auth.username,
        "display_name": auth.display_name,
        "auth_type": auth.auth_type,
        "token_id": auth.token_id,
        "permissions": sorted(auth.permissions),
    }


@router.get("/v1/users")
def list_users(_auth: AuthContext = Depends(require_permission(Permission.USERS_MANAGE))):
    return {"users": user_store.list_users()}


@router.post("/v1/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    _auth: AuthContext = Depends(require_permission(Permission.USERS_MANAGE)),
):
    try:
        user = user_store.create_user(
            username=payload.username,
            display_name=payload.display_name,
            password=payload.password,
            role=payload.role,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"user": user}


@router.patch("/v1/users/{user_id}")
def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    auth: AuthContext = Depends(require_permission(Permission.USERS_MANAGE)),
):
    try:
        updated = user_store.update_user(
            user_id,
            display_name=payload.display_name,
            role=payload.role,
            is_active=payload.is_active,
            password=payload.password,
            actor_user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {"user": updated}
