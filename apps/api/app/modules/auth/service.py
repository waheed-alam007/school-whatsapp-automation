from __future__ import annotations

import logging
import uuid
from datetime import timedelta

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.passwords import verify_password
from app.core.rate_limit import assert_login_allowed, clear_login_failures, record_login_failure
from app.core.time import utcnow
from app.core.tokens import (
    create_access_token,
    decode_access_token,
    hash_refresh_token,
    new_refresh_token,
)
from app.models.school import School
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import SchoolOut, UserOut

logger = logging.getLogger("app.auth")


def user_to_out(user: User, school: School) -> UserOut:
    return UserOut(
        id=user.id,
        email=str(user.email),
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        staff_phone_e164=user.staff_phone_e164,
        alert_on_admission=user.alert_on_admission,
        school=SchoolOut(
            id=school.id,
            name=school.name,
            slug=school.slug,
            timezone=school.timezone,
            status=school.status,
        ),
    )


def login(
    session: Session, *, email: str, password: str, ip: str
) -> tuple[UserOut, str, str]:
    assert_login_allowed(ip, email)
    user = session.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        record_login_failure(ip, email)
        logger.info("login failed", extra={"module_name": "auth"})
        raise AppError("unauthorized", "Invalid email or password")
    school = session.get(School, user.school_id)
    if school is None:
        record_login_failure(ip, email)
        raise AppError("unauthorized", "Invalid email or password")
    if school.status == "suspended":
        raise AppError("forbidden", "School is suspended")
    clear_login_failures(ip, email)
    access_token, refresh_token = issue_session(session, user)
    session.commit()
    logger.info(
        "login succeeded",
        extra={"module_name": "auth", "school_id": str(user.school_id), "user_id": str(user.id)},
    )
    return user_to_out(user, school), access_token, refresh_token


def issue_session(session: Session, user: User) -> tuple[str, str]:
    settings = get_settings()
    refresh_token = new_refresh_token()
    row = RefreshToken(
        id=uuid.uuid4(),
        school_id=user.school_id,
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
        created_at=utcnow(),
    )
    session.add(row)
    access_token = create_access_token(user_id=user.id, school_id=user.school_id, role=user.role)
    return access_token, refresh_token


def refresh_session(session: Session, refresh_token: str | None) -> tuple[UserOut, str, str]:
    if not refresh_token:
        raise AppError("unauthorized", "Refresh token is missing")
    token_hash = hash_refresh_token(refresh_token)
    row = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = utcnow()
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise AppError("unauthorized", "Refresh token is invalid")
    user = session.get(User, row.user_id)
    school = session.get(School, row.school_id)
    if user is None or school is None or not user.is_active or user.school_id != row.school_id:
        raise AppError("unauthorized", "Refresh token is invalid")
    if school.status == "suspended":
        raise AppError("forbidden", "School is suspended")
    row.revoked_at = now
    access_token, new_refresh = issue_session(session, user)
    session.commit()
    return user_to_out(user, school), access_token, new_refresh


def logout(session: Session, refresh_token: str | None) -> None:
    if refresh_token:
        row = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        )
        if row is not None and row.revoked_at is None:
            row.revoked_at = utcnow()
            session.commit()
            return
    session.commit()


def current_user_from_access_token(session: Session, access_token: str | None) -> UserOut:
    if not access_token:
        raise AppError("unauthorized", "Authentication required")
    try:
        payload = decode_access_token(access_token)
        user_id = uuid.UUID(str(payload["sub"]))
        school_id = uuid.UUID(str(payload["school_id"]))
    except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
        raise AppError("unauthorized", "Authentication required") from exc
    user = session.get(User, user_id)
    school = session.get(School, school_id)
    if user is None or school is None or not user.is_active or user.school_id != school_id:
        raise AppError("unauthorized", "Authentication required")
    if school.status == "suspended":
        raise AppError("forbidden", "School is suspended")
    return user_to_out(user, school)
