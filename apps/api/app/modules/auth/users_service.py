from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import insert_audit
from app.core.context import Principal, not_found_if_other_school
from app.core.errors import AppError
from app.core.passwords import hash_password
from app.core.time import utcnow
from app.models.school import School
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.permissions import require_admin
from app.modules.auth.schemas import UserCreateRequest, UserListOut, UserOut, UserPatchRequest
from app.modules.auth.service import user_to_out

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
ALLOWED_ROLES = {"admin", "teacher", "accountant"}


def _validate_phone(phone: str | None) -> str | None:
    if phone is None or phone == "":
        return None
    if not E164.match(phone):
        raise AppError("validation_error", "staff_phone_e164 must be E.164")
    return phone


def _require_alert_phone(alert_on_admission: bool, phone: str | None) -> None:
    if alert_on_admission and not phone:
        raise AppError("validation_error", "alert_on_admission requires staff_phone_e164")


def list_users(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> UserListOut:
    require_admin(principal)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")
    rows = list(
        session.scalars(
            select(User)
            .where(User.school_id == principal.school_id)
            .order_by(User.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return UserListOut(
        items=[user_to_out(row, school) for row in rows],
        limit=limit,
        offset=offset,
    )


def get_user(session: Session, principal: Principal, user_id: uuid.UUID) -> UserOut:
    require_admin(principal)
    user = session.get(User, user_id)
    if user is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(user.school_id, principal)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")
    return user_to_out(user, school)


def create_user(
    session: Session,
    principal: Principal,
    payload: UserCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> UserOut:
    require_admin(principal)
    if payload.role not in ALLOWED_ROLES:
        raise AppError("validation_error", "Invalid role")
    phone = _validate_phone(payload.staff_phone_e164)
    _require_alert_phone(payload.alert_on_admission, phone)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")
    now = utcnow()
    user = User(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        is_active=True,
        staff_phone_e164=phone,
        alert_on_admission=payload.alert_on_admission,
        created_at=now,
        updated_at=now,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Email is already in use") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        metadata={"email": payload.email, "role": payload.role, "fields": ["email", "role"]},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(user)
    return user_to_out(user, school)


def patch_user(
    session: Session,
    principal: Principal,
    user_id: uuid.UUID,
    payload: UserPatchRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> UserOut:
    require_admin(principal)
    user = session.get(User, user_id)
    if user is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(user.school_id, principal)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")

    changed: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changed.append("full_name")
    if payload.role is not None:
        if payload.role not in ALLOWED_ROLES:
            raise AppError("validation_error", "Invalid role")
        user.role = payload.role
        changed.append("role")
    if payload.staff_phone_e164 is not None:
        user.staff_phone_e164 = _validate_phone(payload.staff_phone_e164)
        changed.append("staff_phone_e164")
    if payload.alert_on_admission is not None:
        user.alert_on_admission = payload.alert_on_admission
        changed.append("alert_on_admission")
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changed.append("is_active")
        if payload.is_active is False:
            _revoke_refresh_tokens(session, user)

    _require_alert_phone(user.alert_on_admission, user.staff_phone_e164)
    user.updated_at = utcnow()
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="user.patch",
        entity_type="user",
        entity_id=user.id,
        metadata={"fields": changed},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(user)
    return user_to_out(user, school)


def _revoke_refresh_tokens(session: Session, user: User) -> None:
    now = utcnow()
    tokens = session.scalars(
        select(RefreshToken).where(
            RefreshToken.school_id == user.school_id,
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
    )
    for token in tokens:
        token.revoked_at = now


def count_users(session: Session, school_id: uuid.UUID) -> int:
    return int(
        session.scalar(select(func.count()).select_from(User).where(User.school_id == school_id))
        or 0
    )
