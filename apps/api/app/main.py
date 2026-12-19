from __future__ import annotations

import logging

import redis
from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.csrf_middleware import CsrfMiddleware
from app.core.errors import (
    AppError,
    app_error_handler,
    http_exception_handler,
    validation_error_handler,
)
from app.core.logging import configure_logging
from app.core.middleware import RequestIdMiddleware
from app.wiring import configure as configure_wiring

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("app.main")

app = FastAPI(title=settings.app_name)
app.add_middleware(CsrfMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
configure_wiring(app)


@app.get("/health/live")
def health_live() -> Response:
    return Response(status_code=200)


@app.get("/health/ready")
def health_ready() -> JSONResponse:
    postgres_ok = _check_postgres()
    redis_ok = _check_redis()
    ready = postgres_ok and redis_ok
    body = {
        "status": "ok" if ready else "unavailable",
        "postgres": postgres_ok,
        "redis": redis_ok,
    }
    return JSONResponse(status_code=200 if ready else 503, content=body)


def _check_postgres() -> bool:
    try:
        engine = create_engine(settings.database_url, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except Exception:
        logger.warning("postgres readiness check failed")
        return False


def _check_redis() -> bool:
    client = None
    try:
        client = redis.Redis.from_url(
            settings.redis_url, socket_connect_timeout=2, socket_timeout=2
        )
        return bool(client.ping())
    except Exception:
        logger.warning("redis readiness check failed")
        return False
    finally:
        if client is not None:
            client.close()
