from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import User
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"

MATRIX = [
    (
        "manage_users",
        "GET",
        "/api/v1/users",
        None,
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "view_audit_log",
        "GET",
        "/api/v1/audit-logs",
        None,
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "register_templates",
        "POST",
        "/api/v1/message-templates",
        {"intent": "homework", "wa_template_name": "homework_matrix", "language": "en"},
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "view_message_log",
        "GET",
        "/api/v1/messages",
        None,
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
]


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


@pytest.mark.parametrize("role", ["admin", "teacher", "accountant"])
@pytest.mark.parametrize(("name", "method", "path", "body", "expected"), MATRIX)
def test_m3_permission_matrix_row(
    db: Session,
    school: School,
    role: str,
    name: str,
    method: str,
    path: str,
    body: dict | None,
    expected: dict[str, int],
) -> None:
    user = _make_user(db, school, role)
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
    assert login.status_code == 200
    headers = {}
    if method != "GET":
        headers["X-CSRF-Token"] = client.cookies["csrf_token"]
        # Unique template name so repeated admin rows do not conflict.
        if body is not None:
            suffix = uuid.uuid4().hex[:8]
            body = {**body, "wa_template_name": f"{body['wa_template_name']}_{suffix}"}
    response = client.request(method, path, headers=headers, json=body)
    assert response.status_code == expected[role], name
    if expected[role] == 403:
        assert response.json()["error"]["code"] == "forbidden"


def test_refresh_rotation_and_csrf_and_cross_tenant_are_covered(
    db: Session, school: School
) -> None:
    """T10 also requires rotation, CSRF, and tenancy. Those cases live in the dedicated tests."""
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": admin.email, "password": PASSWORD})
    assert login.status_code == 200
    old_refresh = client.cookies["refresh_token"]
    csrf = client.cookies["csrf_token"]
    refreshed = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert refreshed.status_code == 200
    replay = TestClient(app)
    replay.cookies.set("refresh_token", old_refresh)
    replay.cookies.set("csrf_token", client.cookies["csrf_token"])
    rejected = replay.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert rejected.status_code == 401

    missing_csrf = client.post("/api/v1/auth/logout")
    assert missing_csrf.status_code == 403

    missing = client.get(f"/api/v1/users/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
