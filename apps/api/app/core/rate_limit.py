from __future__ import annotations

import redis

from app.core.config import get_settings
from app.core.errors import AppError


def _client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, decode_responses=True)


def login_failure_keys(ip: str, email: str) -> tuple[str, str]:
    return (f"login:fail:ip:{ip}", f"login:fail:email:{email.lower()}")


def assert_login_allowed(ip: str, email: str) -> None:
    settings = get_settings()
    client = _client()
    try:
        ip_key, email_key = login_failure_keys(ip, email)
        ip_count = int(client.get(ip_key) or 0)
        email_count = int(client.get(email_key) or 0)
        if ip_count >= settings.login_rate_limit or email_count >= settings.login_rate_limit:
            raise AppError("rate_limited", "Too many login attempts")
    finally:
        client.close()


def record_login_failure(ip: str, email: str) -> None:
    settings = get_settings()
    client = _client()
    try:
        for key in login_failure_keys(ip, email):
            count = client.incr(key)
            if count == 1:
                client.expire(key, settings.login_rate_window_seconds)
    finally:
        client.close()


def clear_login_failures(ip: str, email: str) -> None:
    client = _client()
    try:
        client.delete(*login_failure_keys(ip, email))
    finally:
        client.close()
