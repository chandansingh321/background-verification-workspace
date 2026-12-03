"""Authentication routes: registration, login, and current-user inspection."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from agent.api.deps import enforce_rate_limit, get_client_ip, get_current_user
from agent.core.enums import UserRole
from agent.core.exceptions import AuthenticationError, ConflictError
from agent.core.security import create_access_token, hash_password, verify_password
from agent.database.session import get_db
from agent.models.candidate import Candidate
from agent.models.user import User
from agent.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from agent.services.audit_service import record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit("auth_register", limit_override=30))],
)
def register_candidate(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Register a new candidate account and initialize their candidate profile."""
    normalized_email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing is not None:
        raise ConflictError("An account with this email already exists")

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole.CANDIDATE.value,
        is_active=True,
    )
    db.add(user)
    db.flush()

    candidate = Candidate(
        user_id=user.id,
        phone=payload.phone.strip() if payload.phone else None,
        consent_given=False,
    )
    db.add(candidate)
    db.flush()

    record_audit_log(
        db,
        action="user.registered",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        candidate_id=candidate.id,
        details={"role": user.role},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)

    token, expires_in = create_access_token(str(user.id), user.role)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(enforce_rate_limit("auth_login", limit_override=30))],
)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate an existing candidate or administrator and issue a JWT."""
    normalized_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    ip_address = get_client_ip(request)

    if user is None or not verify_password(payload.password, user.password_hash):
        record_audit_log(
            db,
            action="user.login_failed",
            resource_type="user",
            status="failure",
            actor_user_id=user.id if user else None,
            details={"reason": "invalid_credentials"},
            ip_address=ip_address,
            commit=True,
        )
        raise AuthenticationError("Invalid email or password")

    if not user.is_active:
        raise AuthenticationError("User account is inactive")

    candidate_id = user.candidate_profile.id if user.candidate_profile else None
    record_audit_log(
        db,
        action="user.logged_in",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        candidate_id=candidate_id,
        details={"role": user.role},
        ip_address=ip_address,
        commit=True,
    )

    token, expires_in = create_access_token(str(user.id), user.role)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the currently authenticated user's details."""
    return UserResponse.model_validate(current_user)
