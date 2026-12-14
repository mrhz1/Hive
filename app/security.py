import structlog
from fastapi import Depends, Request

from app import lockdown
from app.access_log import AUTH_FAILURE, DENIED, FAILURE, record_access
from app.crud.users import _find_by_username
from app.db import get_cursor
from app.errors import AuthError, PermissionDeniedError
from app.logging_setup import get_logger
from app.schemas import User

log = get_logger(__name__)


def _current_username(request: Request) -> str:
    username = request.headers.get("REMOTE-USER")
    if not username:
        record_access(
            AUTH_FAILURE, outcome=FAILURE, detail="missing REMOTE-USER header"
        )
        raise AuthError("Missing REMOTE-USER header")
    return username


def get_current_user(
    request: Request,
    username: str = Depends(_current_username),
    cursor=Depends(get_cursor),
) -> User:
    user = _find_by_username(cursor, username)
    if user is None:
        record_access(
            AUTH_FAILURE,
            outcome=FAILURE,
            actor_username=username,
            detail="unknown user",
        )
        raise AuthError(f"Unknown user '{username}'")
    if not user.can_sign_in:
        detail = "inactive user" if not user.is_active else f"user status {user.status}"
        record_access(
            AUTH_FAILURE,
            outcome=FAILURE,
            actor_username=username,
            detail=detail,
        )
        raise AuthError(f"User '{username}' is {user.status if user.is_active else 'inactive'}")

    structlog.contextvars.bind_contextvars(actor_id=user.id, actor_role=user.role_name)
    route = request.scope.get("route")
    lockdown.refuse_if_locked(user.permissions, getattr(route, "path", request.url.path))
    return user


def assert_permission(user: User, permission: str) -> User:
    if permission not in user.permissions:
        log.warning(
            "permission_denied",
            required=permission,
            granted=user.permissions,
        )
        record_access(
            DENIED,
            outcome=DENIED,
            actor=user,
            resource_type="permission",
            resource_id=permission,
        )
        raise PermissionDeniedError(
            f"Permission '{permission}' is required for this operation"
        )
    return user


def view_permission(deidentified: bool) -> str:
    return "files:view_deidentified" if deidentified else "files:view_original"


def metadata_permission(deidentified: bool) -> str:
    return "files:deid_metadata" if deidentified else "files:metadata"


def require_permission(permission: str):

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        return assert_permission(current_user, permission)

    return dependency


def require_any_permission(*permissions: str):

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if any(p in current_user.permissions for p in permissions):
            return current_user
        return assert_permission(current_user, permissions[0])

    return dependency
