from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..security.api_auth import AuthContext, require_permission
from ..security.rbac import Permission
from ..storage.token_monitor import get_token_health_report, revoke_expired_tokens
from ..storage.token_store import token_store

router = APIRouter(prefix="/v1/tokens", tags=["Token Management"])
VALID_ROLES = ("operator", "reviewer", "admin")


class CreateTokenRequest(BaseModel):
    token_name: str = Field(..., min_length=1, max_length=100, description="Human-readable token name")
    role: str = Field(..., description="Token role: operator, reviewer, or admin")
    expires_in_days: Optional[int] = Field(None, ge=1, le=365, description="Token expiration in days")
    created_by: Optional[str] = Field(None, description="Creator identifier")


class CreateTokenResponse(BaseModel):
    token_id: str
    token_value: str
    token_name: str
    role: str
    created_at: str
    expires_at: Optional[str]
    warning: str = "Store this token securely. It will not be shown again."


class TokenInfo(BaseModel):
    token_id: str
    token_name: str
    role: str
    created_by: Optional[str]
    created_at: str
    expires_at: Optional[str]
    last_used_at: Optional[str]
    is_active: bool


class TokenUsageLog(BaseModel):
    endpoint: str
    client_ip: Optional[str]
    used_at: str


@router.post("", response_model=CreateTokenResponse, status_code=status.HTTP_201_CREATED)
def create_token(
    request: CreateTokenRequest,
    auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Create a new API token (admin permission required)."""
    if request.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role must be 'operator', 'reviewer', or 'admin'.",
        )

    try:
        token_data = token_store.generate_token(
            token_name=request.token_name,
            role=request.role,
            created_by=request.created_by or auth.username or auth.display_name,
            expires_in_days=request.expires_in_days,
        )
        return CreateTokenResponse(
            token_id=token_data["token_id"],
            token_value=token_data["token_value"],
            token_name=token_data["token_name"],
            role=token_data["role"],
            created_at=token_data["created_at"],
            expires_at=token_data["expires_at"],
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get("", response_model=list[TokenInfo])
def list_tokens(
    include_inactive: bool = Query(False, description="Include revoked tokens"),
    role: Optional[str] = Query(None, description="Filter by role"),
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """List all API tokens without exposing secret values."""
    if role and role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role filter must be 'operator', 'reviewer', or 'admin'.",
        )

    tokens = token_store.list_tokens(include_inactive=include_inactive, role=role)
    return [TokenInfo(**token) for token in tokens]


@router.get("/health-report")
def get_tokens_health_report(
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Get comprehensive token health report."""
    return get_token_health_report()


@router.post("/cleanup/expired", status_code=status.HTTP_200_OK)
def cleanup_expired_tokens(
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Automatically revoke all expired tokens."""
    revoked_ids = revoke_expired_tokens()
    return {
        "revoked_count": len(revoked_ids),
        "revoked_token_ids": revoked_ids,
    }


@router.get("/{token_id}", response_model=TokenInfo)
def get_token(
    token_id: str,
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Get details for a specific token."""
    token = token_store.get_token(token_id)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token not found.",
        )
    return TokenInfo(**token)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_token(
    token_id: str,
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Revoke (deactivate) a token."""
    success = token_store.revoke_token(token_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token not found.",
        )


@router.get("/{token_id}/usage", response_model=list[TokenUsageLog])
def get_token_usage(
    token_id: str,
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of records"),
    _auth: AuthContext = Depends(require_permission(Permission.TOKENS_MANAGE)),
):
    """Get usage statistics for a specific token."""
    token = token_store.get_token(token_id)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token not found.",
        )

    usage_logs = token_store.get_token_usage_stats(token_id, limit=limit)
    return [TokenUsageLog(**log) for log in usage_logs]
