from __future__ import annotations

from collections.abc import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.core.csrf import validate_csrf
from app.core.errors import AppError, error_body


class CsrfMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        try:
            validate_csrf(request)
        except AppError as exc:
            request_id = getattr(request.state, "request_id", None)
            return JSONResponse(
                status_code=exc.status_code,
                content=error_body(exc.code, exc.message, request_id),
            )
        return await call_next(request)
