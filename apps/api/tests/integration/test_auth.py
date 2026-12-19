from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.passwords import hash_password, password_hash_is_argon2id
from app.core.rate_limit import login_failure_keys
from app.main import app
from app.models.school import School
from app.modules.auth.models import RefreshToken, User
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def staff_user(db: Session, school: School) -> User:
    now = datetime.now(UTC)
    user = User(
        id=uuid.uuid4(),
        school_id=school.id,
        email=f"admin-{uuid.uuid4().hex[:8]}@example.test",
        password_hash=hash_password(PASSWORD),
        full_name="School Admin",
        role="admin",
        is_active=True,
        alert_on_admission=False,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()


def _clear_rate_limit(ip: str, email: str) -> None:
    import redis

    client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        client.delete(*login_failure_keys(ip, email))
    finally:
        client.close()


def test_login_sets_cookies_and_returns_user(
    client: TestClient, staff_user: User, school: School
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(staff_user.id)
    assert body["role"] == "admin"
    assert body["school"]["id"] == str(school.id)
    assert "access_token" in response.cookies
    assert "refresh_token" in response.cookies
    assert password_hash_is_argon2id(staff_user.password_hash)


def test_login_bad_password_is_unauthorized_and_sets_no_cookies(
    client: TestClient, staff_user: User
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert "access_token" not in response.cookies
    assert "refresh_token" not in response.cookies


def test_refresh_rotates_token_and_rejects_previous(
    client: TestClient, staff_user: User
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": PASSWORD},
    )
    old_refresh = login.cookies["refresh_token"]
    refreshed = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.cookies["refresh_token"]
    assert new_refresh != old_refresh

    replay = TestClient(app)
    replay.cookies.set("refresh_token", old_refresh)
    replay.cookies.set("csrf_token", client.cookies["csrf_token"])
    rejected = replay.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "unauthorized"


def test_logout_revokes_refresh_token(client: TestClient, staff_user: User, db: Session) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": PASSWORD},
    )
    refresh = client.cookies["refresh_token"]
    csrf = client.cookies["csrf_token"]
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )
    assert logout.status_code == 200

    session = SessionLocal()
    try:
        rows = list(
            session.scalars(select(RefreshToken).where(RefreshToken.user_id == staff_user.id))
        )
        assert rows
        assert all(row.revoked_at is not None for row in rows)
    finally:
        session.close()

    replay = TestClient(app)
    replay.cookies.set("refresh_token", refresh)
    replay.cookies.set("csrf_token", csrf)
    rejected = replay.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf},
    )
    assert rejected.status_code == 401


def test_me_returns_user_and_rejects_missing_or_expired_cookie(
    client: TestClient, staff_user: User
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401

    client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": PASSWORD},
    )
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == staff_user.email

    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": str(staff_user.id),
            "school_id": str(staff_user.school_id),
            "role": staff_user.role,
            "typ": "access",
            "exp": int((datetime.now(UTC) - timedelta(minutes=1)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    expired_client = TestClient(app)
    expired_client.cookies.set("access_token", expired)
    rejected = expired_client.get("/api/v1/auth/me")
    assert rejected.status_code == 401


def test_repeated_login_failures_are_rate_limited(
    client: TestClient, staff_user: User
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    last = None
    for _ in range(get_settings().login_rate_limit):
        last = client.post(
            "/api/v1/auth/login",
            json={"email": staff_user.email, "password": "wrong-password"},
        )
        assert last.status_code == 401
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": staff_user.email, "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    _clear_rate_limit("testclient", staff_user.email)


def test_passwords_and_tokens_are_absent_from_logs(
    client: TestClient, staff_user: User, caplog: pytest.LogCaptureFixture
) -> None:
    _clear_rate_limit("testclient", staff_user.email)
    with caplog.at_level(logging.DEBUG):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": staff_user.email, "password": PASSWORD},
        )
    assert response.status_code == 200
    log_text = caplog.text
    assert PASSWORD not in log_text
    assert response.cookies["access_token"] not in log_text
    assert response.cookies["refresh_token"] not in log_text
    assert staff_user.password_hash not in log_text
