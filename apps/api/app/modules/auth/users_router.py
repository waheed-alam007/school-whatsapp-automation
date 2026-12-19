from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id, not_found_if_other_school
from app.core.db import get_session
from app.core.errors import AppError
from app.models.school import School
from app.modules.auth.models import User
from app.modules.auth.permissions import require_admin
from app.modules.auth.schemas import UserOut
from app.modules.auth.service import user_to_out

router = APIRouter(prefix="/api/v1/users", tags=["users"])


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    school_id: uuid.UUID | None = None,
) -> UserOut:
    principal = get_principal(request, session)
    require_admin(principal)
    ignore_client_school_id(principal, school_id)
    user = session.get(User, user_id)
    if user is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(user.school_id, principal)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")
    return user_to_out(user, school)


@router.patch("/{user_id}", response_model=UserOut)
def patch_user_school_context(
    user_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    school_id: uuid.UUID | None = None,
) -> UserOut:
    principal = get_principal(request, session)
    require_admin(principal)
    ignore_client_school_id(principal, school_id)
    user = session.get(User, user_id)
    if user is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(user.school_id, principal)
    school = session.get(School, principal.school_id)
    if school is None:
        raise AppError("not_found", "Not found")
    return user_to_out(user, school)
