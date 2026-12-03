"""FastAPI dependency injection for auth, RBAC, candidate lookup, and rate limiting."""

from collections.abc import Callable
import uuid

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from agent.core.config import get_settings
from agent.core.enums import UserRole
from agent.core.exceptions import AuthenticationError, AuthorizationError, NotFoundError
from agent.core.security import decode_access_token, rate_limiter
from agent.database.session import get_db
from agent.models.candidate import Candidate
from agent.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str | None:
    """Extract client IP address from forwarded headers or socket peer."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def enforce_rate_limit(scope: str = "api", limit_override: int | None = None) -> Callable:
    """FastAPI dependency enforcing sliding-window rate limits per client IP and scope."""

    def _dependency(request: Request) -> None:
        settings = get_settings()
        limit = limit_override if limit_override is not None else settings.rate_limit_requests_per_minute
        ip = get_client_ip(request) or "unknown"
        rate_limiter.check(f"{scope}:{ip}", limit=limit, window_seconds=60)

    return _dependency


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate Bearer JWT and return the active User ORM instance."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication credentials were not provided")

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AuthenticationError("Invalid authentication token subject") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("User account is inactive or no longer exists")
    return user


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    """Return a dependency restricting access to specified UserRole values."""
    allowed_values = {role.value for role in allowed_roles}

    def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_values:
            raise AuthorizationError("Insufficient permissions for this operation")
        return current_user

    return _role_guard


require_candidate = require_roles(UserRole.CANDIDATE)
require_admin = require_roles(UserRole.ADMIN)


def get_current_candidate(
    current_user: User = Depends(require_roles(UserRole.CANDIDATE, UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> Candidate:
    """Return the Candidate profile linked to the authenticated user."""
    candidate = db.query(Candidate).filter(Candidate.user_id == current_user.id).first()
    if candidate is None:
        raise NotFoundError("Candidate profile not found for current user")
    return candidate
