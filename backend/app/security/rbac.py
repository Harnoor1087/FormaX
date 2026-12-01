from enum import Enum
from typing import Dict, FrozenSet, Iterable, List


class Role(str, Enum):
    OPERATOR = "operator"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class Permission(str, Enum):
    PIPELINE_RUN = "pipeline:run"
    INGESTION_CLASSIFY = "ingestion:classify"
    GENERATIONS_READ_OWN = "generations:read_own"
    GENERATIONS_READ_ALL = "generations:read_all"
    DRAFT_EDIT = "draft:edit"
    DRAFT_APPROVE = "draft:approve"
    EXPORT_DOWNLOAD = "export:download"
    VIDEO_RENDER = "video:render"
    AUDIT_READ = "audit:read"
    TOKENS_MANAGE = "tokens:manage"
    USERS_MANAGE = "users:manage"


ROLE_PERMISSIONS: Dict[Role, FrozenSet[Permission]] = {
    Role.OPERATOR: frozenset(
        {
            Permission.PIPELINE_RUN,
            Permission.INGESTION_CLASSIFY,
            Permission.GENERATIONS_READ_OWN,
        }
    ),
    Role.REVIEWER: frozenset(
        {
            Permission.PIPELINE_RUN,
            Permission.INGESTION_CLASSIFY,
            Permission.GENERATIONS_READ_ALL,
            Permission.DRAFT_EDIT,
            Permission.DRAFT_APPROVE,
            Permission.EXPORT_DOWNLOAD,
            Permission.VIDEO_RENDER,
            Permission.AUDIT_READ,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Permission.USERS_MANAGE,
            Permission.TOKENS_MANAGE,
            Permission.GENERATIONS_READ_ALL,
            Permission.AUDIT_READ,
        }
    ),
}


def normalize_role(role: str | Role) -> Role:
    if isinstance(role, Role):
        return role
    try:
        return Role(str(role).strip().lower())
    except ValueError as exc:
        raise ValueError(
            f"Unsupported role '{role}'. Expected one of: operator, reviewer, admin."
        ) from exc


def permissions_for_role(role: str | Role) -> List[str]:
    resolved = normalize_role(role)
    return sorted(perm.value for perm in ROLE_PERMISSIONS[resolved])


def has_permission(permissions: Iterable[str], required: Permission) -> bool:
    return required.value in set(permissions)
