from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, RefreshToken, User
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"


def _make_user(db: Session, school: School, role: str) -> User:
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


def test_admin_can_create_list_and_patch_users(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    created = client.post(
        "/api/v1/users",
        headers=_csrf(client),
        json={
            "email": f"teacher-{uuid.uuid4().hex[:8]}@example.test",
            "password": "teacher-password",
            "full_name": "Class Teacher",
            "role": "teacher",
            "staff_phone_e164": "+923001234567",
            "alert_on_admission": True,
        },
    )
    assert created.status_code == 200
    user_id = created.json()["id"]
    listed = client.get("/api/v1/users")
    assert listed.status_code == 200
    assert any(item["id"] == user_id for item in listed.json()["items"])
    patched = client.patch(
        f"/api/v1/users/{user_id}",
        headers=_csrf(client),
        json={"full_name": "Updated Teacher"},
    )
    assert patched.status_code == 200
    assert patched.json()["full_name"] == "Updated Teacher"
    db.expire_all()
    audits = list(db.scalars(select(AuditLog).where(AuditLog.school_id == school.id)))
    assert {row.action for row in audits} >= {"user.create", "user.patch"}


def test_teacher_and_accountant_cannot_manage_users(db: Session, school: School) -> None:
    teacher = _make_user(db, school, "teacher")
    accountant = _make_user(db, school, "accountant")
    for user in (teacher, accountant):
        client = TestClient(app)
        _login(client, user.email)
        listed = client.get("/api/v1/users")
        created = client.post(
            "/api/v1/users",
            headers=_csrf(client),
            json={
                "email": f"x-{uuid.uuid4().hex[:8]}@example.test",
                "password": "teacher-password",
                "full_name": "Nope",
                "role": "teacher",
            },
        )
        assert listed.status_code == 403
        assert created.status_code == 403
        assert listed.json()["error"]["code"] == "forbidden"


def test_user_from_another_school_is_not_found(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    other = School(
        id=uuid.uuid4(),
        name="Other",
        slug=f"other-{uuid.uuid4().hex[:10]}",
        timezone="Asia/Karachi",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(other)
    db.commit()
    foreign = _make_user(db, other, "teacher")
    client = TestClient(app)
    _login(client, admin.email)
    response = client.get(f"/api/v1/users/{foreign.id}")
    assert response.status_code == 404
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == foreign.id))
    db.execute(delete(User).where(User.id == foreign.id))
    db.execute(delete(School).where(School.id == other.id))
    db.commit()


def test_alert_on_admission_requires_staff_phone(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    response = client.post(
        "/api/v1/users",
        headers=_csrf(client),
        json={
            "email": f"alert-{uuid.uuid4().hex[:8]}@example.test",
            "password": "teacher-password",
            "full_name": "Alert User",
            "role": "teacher",
            "alert_on_admission": True,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_deactivation_revokes_refresh_tokens(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    teacher = _make_user(db, school, "teacher")
    teacher_client = TestClient(app)
    _login(teacher_client, teacher.email)
    admin_client = TestClient(app)
    _login(admin_client, admin.email)
    patched = admin_client.patch(
        f"/api/v1/users/{teacher.id}",
        headers=_csrf(admin_client),
        json={"is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False
    db.expire_all()
    tokens = list(db.scalars(select(RefreshToken).where(RefreshToken.user_id == teacher.id)))
    assert tokens
    assert all(token.revoked_at is not None for token in tokens)
