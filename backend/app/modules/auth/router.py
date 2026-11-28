"""Authentication endpoints: register, login, refresh (with reuse detection), logout, me."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from app.modules.auth.dependencies import (
    REFRESH_COOKIE_NAME,
    CsrfProtected,
    CurrentUser,
    DbSession,
    clear_auth_cookies,
    set_auth_cookies,
    write_audit_log,
)
from app.modules.auth.models import User, UserSession
from app.modules.auth.schemas import ChangePasswordRequest, LoginRequest, RegisterRequest, UserPublic
from app.modules.profile.models import InvestmentPreference, UserProfile

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> dict[str, Any]:
    strength_error = validate_password_strength(payload.password)
    if strength_error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "WEAK_PASSWORD", "message": strength_error},
        )

    normalized_email = payload.email.strip().lower()
    existing = await session.execute(select(User).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_ALREADY_REGISTERED", "message": "An account with this email already exists."},
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role="user",
    )
    session.add(user)
    await session.flush()

    # Create default profile and investment preferences for the new user.
    session.add(UserProfile(user_id=user.id))
    session.add(InvestmentPreference(user_id=user.id))

    settings = get_settings()
    raw_refresh = generate_refresh_token()
    csrf_token = generate_csrf_token()
    session.add(
        UserSession(
            user_id=user.id,
            refresh_token_hash=hash_token(raw_refresh),
            token_family_id=uuid.uuid4(),
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await write_audit_log(
        session,
        action="AUTH_REGISTER_SUCCESS",
        entity_type="user",
        entity_id=str(user.id),
        user_id=user.id,
        ip_address=_client_ip(request),
    )
    await session.commit()
    await session.refresh(user)

    access_token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
    )
    return _envelope(UserPublic.model_validate(user).model_dump(mode="json"))


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> dict[str, Any]:
    normalized_email = payload.email.strip().lower()
    result = await session.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        await write_audit_log(
            session,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            user_id=user.id if user else None,
            metadata={"reason": "invalid_credentials"},
            ip_address=_client_ip(request),
        )
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    settings = get_settings()
    raw_refresh = generate_refresh_token()
    csrf_token = generate_csrf_token()
    session.add(
        UserSession(
            user_id=user.id,
            refresh_token_hash=hash_token(raw_refresh),
            token_family_id=uuid.uuid4(),
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await write_audit_log(
        session,
        action="AUTH_LOGIN_SUCCESS",
        entity_type="user",
        entity_id=str(user.id),
        user_id=user.id,
        ip_address=_client_ip(request),
    )
    await session.commit()

    access_token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
    )
    return _envelope(UserPublic.model_validate(user).model_dump(mode="json"))


@router.post("/refresh")
async def refresh_session(
    request: Request,
    response: Response,
    session: DbSession,
) -> dict[str, Any]:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "MISSING_REFRESH_TOKEN", "message": "Please sign in again."},
        )

    token_digest = hash_token(raw_refresh)
    result = await session.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_digest)
    )
    existing = result.scalar_one_or_none()
    now = datetime.now(UTC)

    if existing is None:
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Session not recognized."},
        )

    # Reuse detection: an already-rotated token was replayed -> revoke entire family!
    if existing.revoked_at is not None:
        await session.execute(
            update(UserSession)
            .where(UserSession.token_family_id == existing.token_family_id)
            .values(revoked_at=now)
        )
        await write_audit_log(
            session,
            action="AUTH_TOKEN_REUSE_DETECTED",
            entity_type="user_session",
            entity_id=str(existing.token_family_id),
            user_id=existing.user_id,
            ip_address=_client_ip(request),
        )
        await session.commit()
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "TOKEN_REUSE_DETECTED",
                "message": "Suspicious session reuse detected. Please sign in again.",
            },
        )

    if existing.expires_at <= now:
        existing.revoked_at = now
        await session.commit()
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "REFRESH_EXPIRED", "message": "Your session has expired. Please sign in."},
        )

    user_res = await session.execute(select(User).where(User.id == existing.user_id))
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active:
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_INACTIVE", "message": "Account is unavailable."},
        )

    # Rotate refresh token within the same family
    existing.revoked_at = now
    settings = get_settings()
    new_raw_refresh = generate_refresh_token()
    csrf_token = generate_csrf_token()
    session.add(
        UserSession(
            user_id=user.id,
            refresh_token_hash=hash_token(new_raw_refresh),
            token_family_id=existing.token_family_id,
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
            expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await session.commit()

    access_token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=new_raw_refresh,
        csrf_token=csrf_token,
    )
    return _envelope({"refreshed": True})


@router.post("/logout", dependencies=[CsrfProtected])
async def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        await session.execute(
            update(UserSession)
            .where(
                UserSession.refresh_token_hash == hash_token(raw_refresh),
                UserSession.user_id == user.id,
            )
            .values(revoked_at=datetime.now(UTC))
        )
    await write_audit_log(
        session,
        action="AUTH_LOGOUT",
        entity_type="user",
        entity_id=str(user.id),
        user_id=user.id,
        ip_address=_client_ip(request),
    )
    await session.commit()
    clear_auth_cookies(response)
    return _envelope({"logged_out": True})


@router.post("/logout-all", dependencies=[CsrfProtected])
async def logout_all(
    request: Request,
    response: Response,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await write_audit_log(
        session,
        action="AUTH_LOGOUT_ALL",
        entity_type="user",
        entity_id=str(user.id),
        user_id=user.id,
        ip_address=_client_ip(request),
    )
    await session.commit()
    clear_auth_cookies(response)
    return _envelope({"logged_out_all": True})


@router.get("/me")
async def me(user: CurrentUser) -> dict[str, Any]:
    return _envelope(UserPublic.model_validate(user).model_dump(mode="json"))


@router.post("/change-password", dependencies=[CsrfProtected])
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "WRONG_PASSWORD", "message": "Current password is incorrect."},
        )
    strength_error = validate_password_strength(payload.new_password)
    if strength_error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "WEAK_PASSWORD", "message": strength_error},
        )

    user.password_hash = hash_password(payload.new_password)
    now = datetime.now(UTC)
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await write_audit_log(
        session,
        action="AUTH_PASSWORD_CHANGED",
        entity_type="user",
        entity_id=str(user.id),
        user_id=user.id,
        ip_address=_client_ip(request),
    )
    await session.commit()
    clear_auth_cookies(response)
    return _envelope({"password_changed": True})
