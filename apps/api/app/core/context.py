from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.cookies import ACCESS_COOKIE
from app.core.errors import AppError
from app.core.logging import school_id_ctx, user_id_ctx
from app.models.school import School
from app.modules.auth.models import User
from app.modules.auth.service import current_user_from_access_token


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    school_id: uuid.UUID
    role: str
    email: str
    full_name: str


def get_principal(request: Request, session: Session) -> Principal:
    user_out = current_user_from_access_token(session, request.cookies.get(ACCESS_COOKIE))
    school = session.get(School, user_out.school.id)
    if school is None:
        raise AppError("unauthorized", "Authentication required")
    if school.status == "suspended":
        raise AppError("forbidden", "School is suspended")
    user = session.get(User, user_out.id)
    if user is None or not user.is_active:
        raise AppError("unauthorized", "Authentication required")
    school_id_ctx.set(str(school.id))
    user_id_ctx.set(str(user.id))
    request.state.principal = Principal(
        user_id=user.id,
        school_id=school.id,
        role=user.role,
        email=str(user.email),
        full_name=user.full_name,
    )
    return request.state.principal


def ignore_client_school_id(principal: Principal, client_school_id: uuid.UUID | None) -> uuid.UUID:
    """Tenant always comes from the token. A disagreeing client value is ignored."""
    return principal.school_id


def not_found_if_other_school(row_school_id: uuid.UUID | None, principal: Principal) -> None:
    if row_school_id is None or row_school_id != principal.school_id:
        raise AppError("not_found", "Not found")
