from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.audit import insert_audit, sanitize_metadata
from app.core.db import SessionLocal, engine
from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, User
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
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


def test_rolled_back_business_write_leaves_no_audit_row(school: School) -> None:
    session = SessionLocal()
    entity_id = uuid.uuid4()
    try:
        insert_audit(
            session,
            school_id=school.id,
            actor_user_id=None,
            action="user.create",
            entity_type="user",
            entity_id=entity_id,
            metadata={"fields": ["email"]},
        )
        session.rollback()
    finally:
        session.close()
    check = SessionLocal()
    try:
        rows = list(check.scalars(select(AuditLog).where(AuditLog.entity_id == entity_id)))
        assert rows == []
    finally:
        check.close()


def test_committed_user_write_has_matching_audit_row(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": admin.email, "password": PASSWORD})
    assert login.status_code == 200
    created = client.post(
        "/api/v1/users",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
        json={
            "email": f"audit-{uuid.uuid4().hex[:8]}@example.test",
            "password": "teacher-password",
            "full_name": "Audited User",
            "role": "teacher",
        },
    )
    assert created.status_code == 200
    db.expire_all()
    row = db.scalar(
        select(AuditLog).where(
            AuditLog.school_id == school.id,
            AuditLog.entity_id == uuid.UUID(created.json()["id"]),
            AuditLog.action == "user.create",
        )
    )
    assert row is not None


def test_audit_metadata_strips_secrets_and_bodies() -> None:
    clean = sanitize_metadata(
        {
            "fields": ["email"],
            "password": "secret",
            "refresh_token": "abc",
            "body": "full message body",
            "role": "teacher",
        }
    )
    assert clean == {"fields": ["email"], "role": "teacher"}


def test_admin_can_list_audit_logs_and_others_cannot(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    teacher = _make_user(db, school, "teacher")
    accountant = _make_user(db, school, "accountant")
    insert_audit(
        db,
        school_id=school.id,
        actor_user_id=admin.id,
        action="user.create",
        entity_type="user",
        entity_id=admin.id,
        metadata={"fields": ["email"], "password": "nope"},
    )
    db.commit()

    admin_client = TestClient(app)
    admin_client.post("/api/v1/auth/login", json={"email": admin.email, "password": PASSWORD})
    listed = admin_client.get("/api/v1/audit-logs")
    assert listed.status_code == 200
    assert listed.json()["items"]
    metadata = listed.json()["items"][0]["metadata"]
    assert "password" not in metadata

    for user in (teacher, accountant):
        client = TestClient(app)
        client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
        denied = client.get("/api/v1/audit-logs")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"


def test_application_role_still_cannot_mutate_audit_logs(school: School) -> None:
    entity_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO audit_logs (school_id, action, entity_type, entity_id, metadata)
                VALUES (:school_id, 'seed', 'school', :entity_id, '{}'::jsonb)
                """
            ),
            {"school_id": school.id, "entity_id": entity_id},
        )
    with engine.connect() as connection:
        connection.execute(text("SET ROLE school_app"))
        try:
            connection.execute(
                text("UPDATE audit_logs SET action = 'nope' WHERE entity_id = :entity_id"),
                {"entity_id": entity_id},
            )
            connection.commit()
            raise AssertionError("update should fail")
        except DBAPIError:
            connection.rollback()
    with engine.connect() as connection:
        connection.execute(text("SET ROLE school_app"))
        try:
            connection.execute(
                text("DELETE FROM audit_logs WHERE entity_id = :entity_id"),
                {"entity_id": entity_id},
            )
            connection.commit()
            raise AssertionError("delete should fail")
        except DBAPIError:
            connection.rollback()
    with engine.begin() as connection:
        connection.execute(text("RESET ROLE"))
        connection.execute(
            text("DELETE FROM audit_logs WHERE entity_id = :entity_id"),
            {"entity_id": entity_id},
        )
