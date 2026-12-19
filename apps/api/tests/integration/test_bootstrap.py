from __future__ import annotations

import uuid

from app.core.db import SessionLocal
from app.core.passwords import password_hash_is_argon2id
from app.main import app
from app.models.school import School
from app.modules.auth.bootstrap import bootstrap_first_school
from app.modules.auth.models import RefreshToken, User
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select


def _school_count() -> int:
    session = SessionLocal()
    try:
        return int(session.scalar(select(func.count()).select_from(School)) or 0)
    finally:
        session.close()


def test_bootstrap_creates_school_and_admin_and_second_run_fails() -> None:
    if _school_count() != 0:
        session = SessionLocal()
        try:
            schools = list(session.scalars(select(School)))
        finally:
            session.close()
        # The success path needs an empty database. Existing fixture schools
        # from other tests are cleaned by those tests; leftover rows fail here.
        assert schools == []

    session = SessionLocal()
    slug = f"boot-{uuid.uuid4().hex[:10]}"
    email = f"boot-{uuid.uuid4().hex[:8]}@example.test"
    password = "bootstrap-password"
    try:
        school, admin = bootstrap_first_school(
            session,
            school_name="Bootstrap School",
            slug=slug,
            timezone="Asia/Karachi",
            admin_email=email,
            admin_password=password,
            admin_name="Bootstrap Admin",
        )
        assert password_hash_is_argon2id(admin.password_hash)
        school_id = school.id
        admin_id = admin.id
    finally:
        session.close()

    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    assert login.json()["role"] == "admin"

    session = SessionLocal()
    try:
        try:
            bootstrap_first_school(
                session,
                school_name="Another School",
                slug=f"boot-{uuid.uuid4().hex[:10]}",
                timezone="Asia/Karachi",
                admin_email=f"other-{uuid.uuid4().hex[:8]}@example.test",
                admin_password=password,
                admin_name="Other Admin",
            )
            raise AssertionError("second bootstrap should fail")
        except ValueError as exc:
            assert "already has a school" in str(exc)
        admin_count = session.scalar(
            select(func.count()).select_from(User).where(User.school_id == school_id)
        )
        assert admin_count == 1
    finally:
        session.execute(delete(RefreshToken).where(RefreshToken.user_id == admin_id))
        session.execute(delete(User).where(User.id == admin_id))
        session.execute(delete(School).where(School.id == school_id))
        session.commit()
        session.close()


def test_api_startup_does_not_insert_default_admin() -> None:
    session = SessionLocal()
    try:
        before = int(session.scalar(select(func.count()).select_from(User)) or 0)
    finally:
        session.close()
    TestClient(app).get("/health/live")
    session = SessionLocal()
    try:
        after = int(session.scalar(select(func.count()).select_from(User)) or 0)
    finally:
        session.close()
    assert after == before
