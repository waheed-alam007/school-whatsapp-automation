from __future__ import annotations

import hmac
import secrets

from fastapi import Request, Response

from app.core.cookies import CSRF_COOKIE, cookie_kwargs
from app.core.errors import AppError

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_EXEMPT_PATHS = {"/api/v1/auth/login"}


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_csrf_cookie(response: Response, token: str | None = None) -> str:
    value = token or new_csrf_token()
    response.set_cookie(CSRF_COOKIE, value, **cookie_kwargs(httponly=False))
    return value


def csrf_required(request: Request) -> bool:
    if request.method in SAFE_METHODS:
        return False
    path = request.url.path
    if not path.startswith("/api/v1"):
        return False
    return path not in CSRF_EXEMPT_PATHS


def validate_csrf(request: Request) -> None:
    if not csrf_required(request):
        return
    cookie_token = request.cookies.get(CSRF_COOKIE)
    header_token = request.headers.get(CSRF_HEADER)
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
    ):
        raise AppError("forbidden", "CSRF token is missing or invalid")
