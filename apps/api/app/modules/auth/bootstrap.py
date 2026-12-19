from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.passwords import hash_password, password_hash_is_argon2id
from app.core.time import utcnow
from app.models.school import School
from app.modules.auth.models import User


def bootstrap_first_school(
    session: Session,
    *,
    school_name: str,
    slug: str,
    timezone: str,
    admin_email: str,
    admin_password: str,
    admin_name: str,
) -> tuple[School, User]:
    existing = session.scalar(select(func.count()).select_from(School)) or 0
    if existing:
        raise ValueError("database already has a school")
    now = utcnow()
    school = School(
        id=uuid.uuid4(),
        name=school_name,
        slug=slug,
        timezone=timezone,
        status="active",
        created_at=now,
        updated_at=now,
    )
    password_hash = hash_password(admin_password)
    if not password_hash_is_argon2id(password_hash):
        raise RuntimeError("password hash is not Argon2id")
    admin = User(
        id=uuid.uuid4(),
        school_id=school.id,
        email=admin_email,
        password_hash=password_hash,
        full_name=admin_name,
        role="admin",
        is_active=True,
        alert_on_admission=False,
        created_at=now,
        updated_at=now,
    )
    session.add(school)
    session.flush()
    session.add(admin)
    session.commit()
    session.refresh(school)
    session.refresh(admin)
    return school, admin
