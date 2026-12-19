from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import RefreshToken, User
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"


def _make_user(db: Session, school: School, role: str = "admin") -> User:
    now = datetime.now(UTC)
    user = User(
        id=uuid.uuid4(),
        school_id=school.id,
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.test",
        password_hash=hash_password(PASSWORD),
        full_name=f"{role.title()} User",
        role=role,
        is_active=True,
        alert_on_admission=False,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(client: TestClient, email: str) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_mutation_without_matching_csrf_is_rejected(db: Session, school: School) -> None:
    user = _make_user(db, school)
    client = TestClient(app)
    try:
        _login(client, user.email)
        missing = client.post("/api/v1/auth/logout")
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "forbidden"
        mismatch = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "nope"})
        assert mismatch.status_code == 403
    finally:
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
        db.execute(delete(User).where(User.id == user.id))
        db.commit()


def test_auth_cookie_flags(db: Session, school: School) -> None:
    user = _make_user(db, school)
    client = TestClient(app)
    try:
        response = client.post(
            "/api/v1/auth/login", json={"email": user.email, "password": PASSWORD}
        )
        cookies = response.headers.get_list("set-cookie")
        access = next(value for value in cookies if value.startswith("access_token="))
        refresh = next(value for value in cookies if value.startswith("refresh_token="))
        csrf = next(value for value in cookies if value.startswith("csrf_token="))
        assert "HttpOnly" in access
        assert "SameSite=lax" in access.lower() or "samesite=lax" in access.lower()
        assert "HttpOnly" in refresh
        assert "samesite=lax" in refresh.lower()
        assert "HttpOnly" not in csrf
        assert "samesite=lax" in csrf.lower()
    finally:
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
        db.execute(delete(User).where(User.id == user.id))
        db.commit()


def test_login_ignores_client_school_id(db: Session, school: School) -> None:
    user = _make_user(db, school)
    client = TestClient(app)
    try:
        other = uuid.uuid4()
        response = client.post(
            "/api/v1/auth/login",
            json={"email": user.email, "password": PASSWORD, "school_id": str(other)},
        )
        assert response.status_code == 200
        assert response.json()["school"]["id"] == str(school.id)
        me = client.get("/api/v1/auth/me", params={"school_id": str(other)})
        assert me.status_code == 200
        assert me.json()["school"]["id"] == str(school.id)
    finally:
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
        db.execute(delete(User).where(User.id == user.id))
        db.commit()


def test_cross_tenant_user_read_and_write_return_not_found(db: Session, school: School) -> None:
    other = School(
        id=uuid.uuid4(),
        name="Other School",
        slug=f"other-{uuid.uuid4().hex[:10]}",
        timezone="Asia/Karachi",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(other)
    db.commit()
    home_user = _make_user(db, school)
    foreign_user = _make_user(db, other)
    client = TestClient(app)
    try:
        _login(client, home_user.email)
        missing = client.get(f"/api/v1/users/{uuid.uuid4()}")
        foreign = client.get(f"/api/v1/users/{foreign_user.id}")
        assert missing.status_code == 404
        assert foreign.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
        assert foreign.json()["error"]["code"] == "not_found"
        assert missing.json()["error"]["message"] == foreign.json()["error"]["message"]

        write = client.patch(
            f"/api/v1/users/{foreign_user.id}",
            headers=_csrf(client),
            json={"full_name": "Nope"},
        )
        assert write.status_code == 404
        assert write.json()["error"]["code"] == "not_found"
    finally:
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == home_user.id))
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == foreign_user.id))
        db.execute(delete(User).where(User.id.in_([home_user.id, foreign_user.id])))
        db.execute(delete(School).where(School.id == other.id))
        db.commit()


def test_suspended_school_rejects_staff_api(db: Session, school: School) -> None:
    user = _make_user(db, school)
    client = TestClient(app)
    try:
        _login(client, user.email)
        school.status = "suspended"
        db.add(school)
        db.commit()
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 403
        assert me.json()["error"]["code"] == "forbidden"
        login = TestClient(app).post(
            "/api/v1/auth/login", json={"email": user.email, "password": PASSWORD}
        )
        assert login.status_code == 403
    finally:
        school.status = "active"
        db.add(school)
        db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
        db.execute(delete(User).where(User.id == user.id))
        db.commit()
