from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, User
from app.modules.students.models import Enrollment, Guardian, Section, Student, TeacherAssignment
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


def _section(db: Session, school: School, name: str = "A") -> Section:
    now = datetime.now(UTC)
    section = Section(
        id=uuid.uuid4(),
        school_id=school.id,
        academic_year="2026",
        grade_label="5",
        name=name,
        created_at=now,
        updated_at=now,
    )
    db.add(section)
    db.commit()
    db.refresh(section)
    return section


def _enroll(db: Session, school: School, student_id: uuid.UUID, section_id: uuid.UUID) -> None:
    now = datetime.now(UTC)
    db.add(
        Enrollment(
            id=uuid.uuid4(),
            school_id=school.id,
            student_id=student_id,
            section_id=section_id,
            started_on=date(2026, 4, 1),
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()


def _assign(db: Session, school: School, user_id: uuid.UUID, section_id: uuid.UUID) -> None:
    db.add(
        TeacherAssignment(
            id=uuid.uuid4(),
            school_id=school.id,
            user_id=user_id,
            section_id=section_id,
            subject_id=None,
            created_at=datetime.now(UTC),
        )
    )
    db.commit()


def test_admin_can_create_and_edit_students_and_guardians(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    created = client.post(
        "/api/v1/students",
        headers=_csrf(client),
        json={
            "admission_no": "ADM-1",
            "first_name": "Ali",
            "last_name": "Khan",
            "date_of_birth": "2015-03-02",
            "gender": "male",
        },
    )
    assert created.status_code == 200
    student_id = created.json()["id"]
    patched = client.patch(
        f"/api/v1/students/{student_id}",
        headers=_csrf(client),
        json={"last_name": "Ahmed"},
    )
    assert patched.status_code == 200
    assert patched.json()["last_name"] == "Ahmed"

    guardian = client.post(
        f"/api/v1/students/{student_id}/guardians",
        headers=_csrf(client),
        json={
            "full_name": "Nadia Khan",
            "phone_e164": "+923001234567",
            "relationship": "mother",
            "is_primary": True,
            "whatsapp_consent": True,
        },
    )
    assert guardian.status_code == 200
    assert guardian.json()["phone_e164"] == "+923001234567"
    assert guardian.json()["whatsapp_opt_in_at"] is not None
    guardian_id = guardian.json()["id"]
    updated = client.patch(
        f"/api/v1/guardians/{guardian_id}",
        headers=_csrf(client),
        json={"full_name": "Nadia Ahmed"},
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Nadia Ahmed"

    listed = client.get("/api/v1/students")
    assert listed.status_code == 200
    assert any(item["id"] == student_id for item in listed.json()["items"])
    guardians = client.get(f"/api/v1/students/{student_id}/guardians")
    assert guardians.status_code == 200
    assert guardians.json()["items"][0]["id"] == guardian_id

    db.expire_all()
    actions = {
        row.action
        for row in db.scalars(select(AuditLog).where(AuditLog.school_id == school.id))
    }
    assert {"student.create", "student.patch", "guardian.create", "guardian.patch"} <= actions


def test_accountant_can_view_students_and_cannot_write(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    accountant = _make_user(db, school, "accountant")
    admin_client = TestClient(app)
    _login(admin_client, admin.email)
    created = admin_client.post(
        "/api/v1/students",
        headers=_csrf(admin_client),
        json={"admission_no": "ADM-2", "first_name": "Sara", "last_name": "Ali"},
    )
    student_id = created.json()["id"]

    client = TestClient(app)
    _login(client, accountant.email)
    listed = client.get("/api/v1/students")
    assert listed.status_code == 200
    detail = client.get(f"/api/v1/students/{student_id}")
    assert detail.status_code == 200
    guardians = client.get(f"/api/v1/students/{student_id}/guardians")
    assert guardians.status_code == 200
    denied = client.post(
        "/api/v1/students",
        headers=_csrf(client),
        json={"admission_no": "ADM-3", "first_name": "No", "last_name": "Write"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    patch_denied = client.patch(
        f"/api/v1/students/{student_id}",
        headers=_csrf(client),
        json={"first_name": "Nope"},
    )
    assert patch_denied.status_code == 403


def test_teacher_sees_assigned_section_students_only(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    teacher = _make_user(db, school, "teacher")
    assigned = _section(db, school, "A")
    other = _section(db, school, "B")
    admin_client = TestClient(app)
    _login(admin_client, admin.email)
    visible = admin_client.post(
        "/api/v1/students",
        headers=_csrf(admin_client),
        json={"admission_no": "ADM-4", "first_name": "In", "last_name": "Scope"},
    ).json()
    hidden = admin_client.post(
        "/api/v1/students",
        headers=_csrf(admin_client),
        json={"admission_no": "ADM-5", "first_name": "Out", "last_name": "Scope"},
    ).json()
    _enroll(db, school, uuid.UUID(visible["id"]), assigned.id)
    _enroll(db, school, uuid.UUID(hidden["id"]), other.id)
    _assign(db, school, teacher.id, assigned.id)

    client = TestClient(app)
    _login(client, teacher.email)
    listed = client.get("/api/v1/students")
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.json()["items"]}
    assert visible["id"] in ids
    assert hidden["id"] not in ids
    assert client.get(f"/api/v1/students/{visible['id']}").status_code == 200
    denied = client.get(f"/api/v1/students/{hidden['id']}")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    write_denied = client.patch(
        f"/api/v1/students/{visible['id']}",
        headers=_csrf(client),
        json={"first_name": "Nope"},
    )
    assert write_denied.status_code == 403


def test_cross_tenant_student_and_guardian_ids_return_not_found(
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
    foreign_student = Student(
        id=uuid.uuid4(),
        school_id=other.id,
        admission_no="X-1",
        first_name="Other",
        last_name="Student",
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(foreign_student)
    db.flush()
    foreign_guardian = Guardian(
        id=uuid.uuid4(),
        school_id=other.id,
        student_id=foreign_student.id,
        full_name="Other Parent",
        phone_e164="+923009999999",
        relationship="father",
        is_primary=True,
        created_at=now,
        updated_at=now,
    )
    db.add(foreign_guardian)
    db.commit()
    try:
        client = TestClient(app)
        _login(client, admin.email)
        missing_student = client.get(f"/api/v1/students/{foreign_student.id}")
        assert missing_student.status_code == 404
        assert missing_student.json()["error"]["code"] == "not_found"
        missing_guardian = client.patch(
            f"/api/v1/guardians/{foreign_guardian.id}",
            headers=_csrf(client),
            json={"full_name": "Nope"},
        )
        assert missing_guardian.status_code == 404
        assert missing_guardian.json()["error"]["code"] == "not_found"
    finally:
        db.rollback()
        db.execute(delete(Guardian).where(Guardian.school_id == other.id))
        db.execute(delete(Student).where(Student.school_id == other.id))
        db.execute(delete(School).where(School.id == other.id))
        db.commit()


def test_guardian_phone_must_be_e164(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    created = client.post(
        "/api/v1/students",
        headers=_csrf(client),
        json={"admission_no": "ADM-6", "first_name": "Phone", "last_name": "Check"},
    )
    student_id = created.json()["id"]
    rejected = client.post(
        f"/api/v1/students/{student_id}/guardians",
        headers=_csrf(client),
        json={
            "full_name": "Parent",
            "phone_e164": "03001234567",
            "relationship": "mother",
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"
