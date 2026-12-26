"""Authentication routes: register, login, local-dev account mode, and /auth/me."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    is_local_dev_auth_enabled,
    verify_password,
)
from app.db.session import get_db
from app.models.core import AuditEvent, Project, User
from app.schemas.auth import (
    AuthModeResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

LOCAL_DEV_EMAIL = "local-dev@devopsmind.local"
LOCAL_DEV_NAME = "Local Dev User"
DEFAULT_PROJECT_NAME = "Default Workspace"


def _issue_token_response(user: User, settings: Settings) -> TokenResponse:
    token, expires_in = create_access_token(
        user_id=user.id,
        email=user.email,
        secret_key=settings.secret_key,
        expires_minutes=settings.access_token_expire_minutes,
        is_local_dev=user.is_local_dev,
    )
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


def _ensure_default_project(db: Session, user: User) -> Project:
    existing = db.scalar(
        select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.asc())
    )
    if existing is not None:
        return existing
    project = Project(
        owner_id=user.id,
        name=DEFAULT_PROJECT_NAME,
        description="Starter workspace for incident investigations.",
    )
    db.add(project)
    db.flush()
    return project


@router.get("/mode", response_model=AuthModeResponse)
def get_auth_mode(settings: Annotated[Settings, Depends(get_settings)]) -> AuthModeResponse:
    """Expose whether clearly marked local-dev account sign-in is enabled."""
    return AuthModeResponse(
        local_dev_auth_mode=is_local_dev_auth_enabled(settings),
        environment=settings.app_env,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Create a new user account, starter project, and return a Bearer token."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        is_local_dev=False,
        is_active=True,
    )
    db.add(user)
    db.flush()
    _ensure_default_project(db, user)
    db.add(
        AuditEvent(
            actor_id=user.id,
            action="auth.register",
            safe_metadata_json={"email": user.email, "is_local_dev": False},
        )
    )
    db.commit()
    db.refresh(user)
    return _issue_token_response(user, settings)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Authenticate an existing password-based account and issue a Bearer token."""
    user = db.scalar(select(User).where(User.email == payload.email))
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    db.add(
        AuditEvent(
            actor_id=user.id,
            action="auth.login",
            safe_metadata_json={"is_local_dev": user.is_local_dev},
        )
    )
    db.commit()
    return _issue_token_response(user, settings)


@router.post("/local-dev", response_model=TokenResponse)
def local_dev_login(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Sign in using the clearly marked local-dev account (development/test only)."""
    if not is_local_dev_auth_enabled(settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local development account mode is disabled.",
        )

    user = db.scalar(select(User).where(User.email == LOCAL_DEV_EMAIL))
    if user is None:
        user = User(
            email=LOCAL_DEV_EMAIL,
            password_hash=None,
            full_name=LOCAL_DEV_NAME,
            is_local_dev=True,
            is_active=True,
        )
        db.add(user)
        db.flush()

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local development account is inactive.",
        )

    _ensure_default_project(db, user)
    db.add(
        AuditEvent(
            actor_id=user.id,
            action="auth.local_dev_login",
            safe_metadata_json={"is_local_dev": True},
        )
    )
    db.commit()
    db.refresh(user)
    return _issue_token_response(user, settings)


@router.get("/me", response_model=UserResponse)
def get_me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    """Return the authenticated user's profile (never includes password_hash)."""
    return UserResponse.model_validate(current_user)
