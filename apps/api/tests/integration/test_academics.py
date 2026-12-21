from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, User
from app.modules.students.models import Section, Subject, TeacherAssignment
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select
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


def test_admin_can_manage_sections_subjects_enrollments_and_assignments(
    db: Session, school: School
) -> None:
    admin = _make_user(db, school, "admin")
    teacher = _make_user(db, school, "teacher")
    client = TestClient(app)
    _login(client, admin.email)

    section = client.post(
        "/api/v1/sections",
        headers=_csrf(client),
        json={"academic_year": "2026", "grade_label": "5", "name": "A"},
    )
    assert section.status_code == 200
    section_id = section.json()["id"]
    patched_section = client.patch(
        f"/api/v1/sections/{section_id}",
        headers=_csrf(client),
        json={"name": "B"},
    )
    assert patched_section.status_code == 200
    assert patched_section.json()["name"] == "B"

    subject = client.post(
        "/api/v1/subjects",
        headers=_csrf(client),
        json={"name": "Mathematics"},
    )
    assert subject.status_code == 200
    subject_id = subject.json()["id"]
    patched_subject = client.patch(
        f"/api/v1/subjects/{subject_id}",
        headers=_csrf(client),
        json={"name": "Maths"},
    )
    assert patched_subject.status_code == 200

    student = client.post(
        "/api/v1/students",
        headers=_csrf(client),
        json={"admission_no": "ADM-10", "first_name": "Ali", "last_name": "Khan"},
    )
    student_id = student.json()["id"]
    enrolled = client.post(
        f"/api/v1/sections/{section_id}/enrollments",
        headers=_csrf(client),
        json={"student_id": student_id, "started_on": "2026-04-01"},
    )
    assert enrolled.status_code == 200
    roster = client.get(f"/api/v1/sections/{section_id}/students")
    assert roster.status_code == 200
    assert roster.json()["items"][0]["id"] == student_id

    assignment = client.post(
        "/api/v1/teacher-assignments",
        headers=_csrf(client),
        json={"user_id": str(teacher.id), "section_id": section_id, "subject_id": subject_id},
    )
    assert assignment.status_code == 200
    assignment_id = assignment.json()["id"]
    listed = client.get("/api/v1/teacher-assignments")
    assert listed.status_code == 200
    deleted = client.delete(
        f"/api/v1/teacher-assignments/{assignment_id}",
        headers=_csrf(client),
    )
    assert deleted.status_code == 200

    db.expire_all()
    actions = {
        row.action
        for row in db.scalars(select(AuditLog).where(AuditLog.school_id == school.id))
    }
    assert {
        "section.create",
        "section.patch",
        "subject.create",
        "subject.patch",
        "enrollment.create",
        "teacher_assignment.create",
        "teacher_assignment.delete",
    } <= actions


def test_teacher_and_accountant_cannot_manage_academics(db: Session, school: School) -> None:
    teacher = _make_user(db, school, "teacher")
    accountant = _make_user(db, school, "accountant")
    for user in (teacher, accountant):
        client = TestClient(app)
        _login(client, user.email)
        assert client.get("/api/v1/sections").status_code == 200
        assert client.get("/api/v1/subjects").status_code == 200
        denied = client.post(
            "/api/v1/sections",
            headers=_csrf(client),
            json={"academic_year": "2026", "grade_label": "5", "name": "A"},
        )
        assert denied.status_code == 403
        subject_denied = client.post(
            "/api/v1/subjects",
            headers=_csrf(client),
            json={"name": "Science"},
        )
        assert subject_denied.status_code == 403
        assignment_denied = client.post(
            "/api/v1/teacher-assignments",
            headers=_csrf(client),
            json={
                "user_id": str(teacher.id),
                "section_id": str(uuid.uuid4()),
            },
        )
        assert assignment_denied.status_code == 403


def test_assignment_for_non_teacher_is_rejected(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    accountant = _make_user(db, school, "accountant")
    client = TestClient(app)
    _login(client, admin.email)
    section = client.post(
        "/api/v1/sections",
        headers=_csrf(client),
        json={"academic_year": "2026", "grade_label": "6", "name": "A"},
    ).json()
    rejected = client.post(
        "/api/v1/teacher-assignments",
        headers=_csrf(client),
        json={"user_id": str(accountant.id), "section_id": section["id"]},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"


def test_assignment_foreign_keys_are_composite(db: Session, school: School) -> None:
    inspector = inspect(db.get_bind())
    fks = inspector.get_foreign_keys("teacher_assignments")
    constrained = {tuple(fk["constrained_columns"]) for fk in fks}
    assert ("school_id", "user_id") in constrained
    assert ("school_id", "section_id") in constrained
    assert ("school_id", "subject_id") in constrained


def test_cross_tenant_section_and_assignment_return_not_found(
    db: Session, school: School
) -> None:
    admin = _make_user(db, school, "admin")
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
    now = datetime.now(UTC)
    section = Section(
        id=uuid.uuid4(),
        school_id=other.id,
        academic_year="2026",
        grade_label="5",
        name="A",
        created_at=now,
        updated_at=now,
    )
    subject = Subject(
        id=uuid.uuid4(),
        school_id=other.id,
        name="Math",
        created_at=now,
        updated_at=now,
    )
    db.add(section)
    db.add(subject)
    db.commit()
    try:
        client = TestClient(app)
        _login(client, admin.email)
        missing = client.patch(
            f"/api/v1/sections/{section.id}",
            headers=_csrf(client),
            json={"name": "Z"},
        )
        assert missing.status_code == 404
        roster = client.get(f"/api/v1/sections/{section.id}/students")
        assert roster.status_code == 404
        assignment_missing = client.delete(
            f"/api/v1/teacher-assignments/{uuid.uuid4()}",
            headers=_csrf(client),
        )
        assert assignment_missing.status_code == 404
        foreign_subject = client.patch(
            f"/api/v1/subjects/{subject.id}",
            headers=_csrf(client),
            json={"name": "Nope"},
        )
        assert foreign_subject.status_code == 404
    finally:
        db.rollback()
        db.execute(delete(TeacherAssignment).where(TeacherAssignment.school_id == other.id))
        db.execute(delete(Section).where(Section.school_id == other.id))
        db.execute(delete(Subject).where(Subject.school_id == other.id))
        db.execute(delete(School).where(School.id == other.id))
        db.commit()
