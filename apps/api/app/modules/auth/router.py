from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.cookies import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    clear_auth_cookies,
    set_auth_cookies,
)
from app.core.db import get_session
from app.modules.auth.schemas import LoginRequest, UserOut
from app.modules.auth.service import current_user_from_access_token, login, logout, refresh_session

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.post("/login", response_model=UserOut)
def login_endpoint(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> UserOut:
    # Tenant comes from the authenticated user after login, never from the body.
    _ = payload.school_id
    user, access_token, refresh_token = login(
        session, email=payload.email, password=payload.password, ip=_client_ip(request)
    )
    set_auth_cookies(response, access_token=access_token, refresh_token=refresh_token)
    return user


@router.post("/refresh", response_model=UserOut)
def refresh_endpoint(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> UserOut:
    user, access_token, refresh_token = refresh_session(
        session, request.cookies.get(REFRESH_COOKIE)
    )
    set_auth_cookies(response, access_token=access_token, refresh_token=refresh_token)
    return user


@router.post("/logout")
def logout_endpoint(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    logout(session, request.cookies.get(REFRESH_COOKIE))
    clear_auth_cookies(response)
    return {"status": "ok"}


@router.get("/me", response_model=UserOut)
def me_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> UserOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, None)
    return current_user_from_access_token(session, request.cookies.get(ACCESS_COOKIE))
