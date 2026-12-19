from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.db import get_session
from app.modules.auth.schemas import UserCreateRequest, UserListOut, UserOut, UserPatchRequest
from app.modules.auth.users_service import create_user, get_user, list_users, patch_user

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _client_ip(request: Request) -> str | None:
    if request.client and request.client.host:
        return request.client.host
    return None


@router.get("", response_model=UserListOut)
def list_users_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> UserListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_users(session, principal, limit=limit, offset=offset)


@router.post("", response_model=UserOut)
def create_user_endpoint(
    payload: UserCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> UserOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_user(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{user_id}", response_model=UserOut)
def get_user_endpoint(
    user_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    school_id: uuid.UUID | None = None,
) -> UserOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return get_user(session, principal, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def patch_user_endpoint(
    user_id: uuid.UUID,
    payload: UserPatchRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> UserOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return patch_user(
        session,
        principal,
        user_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
