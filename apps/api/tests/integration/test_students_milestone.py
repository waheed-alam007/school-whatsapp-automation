from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest
from app.core.db import engine
from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import User
from app.modules.students.models import Enrollment, Section, Student, TeacherAssignment
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"
CSV = (
    "admission_no,first_name,last_name,guardian_full_name,guardian_phone_e164,"
    "guardian_relationship,academic_year,grade_label,section_name\n"
    "ADM-70,Ali,Khan,Nadia,+923001234567,mother,2026,5,A\n"
)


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


def test_mismatched_school_id_on_composite_fk_is_rejected() -> None:
    school_a = uuid.uuid4()
    school_b = uuid.uuid4()
    student_a = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO schools (id, name, slug, timezone, status)
                VALUES
                    (:school_a, 'School A', :slug_a, 'Asia/Karachi', 'active'),
                    (:school_b, 'School B', :slug_b, 'Asia/Karachi', 'active')
                """
            ),
            {
                "school_a": school_a,
                "school_b": school_b,
                "slug_a": f"fk-a-{school_a.hex[:8]}",
                "slug_b": f"fk-b-{school_b.hex[:8]}",
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO students (
                    id, school_id, admission_no, first_name, last_name, status
                ) VALUES (
                    :student_a, :school_a, 'FK-1', 'Ali', 'Khan', 'active'
                )
                """
            ),
            {"student_a": student_a, "school_a": school_a},
        )
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO guardians (
                        id, school_id, student_id, full_name, phone_e164, relationship
                    ) VALUES (
                        :id, :school_b, :student_a, 'Parent', '+923001111111', 'mother'
                    )
                    """
                ),
                {"id": uuid.uuid4(), "school_b": school_b, "student_a": student_a},
            )
        raise AssertionError("mismatched school_id on composite FK should fail")
    except (IntegrityError, DBAPIError):
        pass
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM guardians WHERE student_id = :student_a"),
                {"student_a": student_a},
            )
            connection.execute(
                text("DELETE FROM students WHERE id = :student_a"), {"student_a": student_a}
            )
            connection.execute(
                text("DELETE FROM schools WHERE id IN (:school_a, :school_b)"),
                {"school_a": school_a, "school_b": school_b},
            )


def test_teacher_scope_allows_assigned_section_and_denies_others(
    db: Session, school: School
) -> None:
    teacher = _make_user(db, school, "teacher")
    now = datetime.now(UTC)
    assigned = Section(
        id=uuid.uuid4(),
        school_id=school.id,
        academic_year="2026",
        grade_label="5",
        name="A",
        created_at=now,
        updated_at=now,
    )
    other = Section(
        id=uuid.uuid4(),
        school_id=school.id,
        academic_year="2026",
        grade_label="5",
        name="B",
        created_at=now,
        updated_at=now,
    )
    visible = Student(
        id=uuid.uuid4(),
        school_id=school.id,
        admission_no="T-1",
        first_name="In",
        last_name="Scope",
        status="active",
        created_at=now,
        updated_at=now,
    )
    hidden = Student(
        id=uuid.uuid4(),
        school_id=school.id,
        admission_no="T-2",
        first_name="Out",
        last_name="Scope",
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add_all([assigned, other, visible, hidden])
    db.flush()
    db.add_all(
        [
            Enrollment(
                id=uuid.uuid4(),
                school_id=school.id,
                student_id=visible.id,
                section_id=assigned.id,
                started_on=date(2026, 4, 1),
                created_at=now,
                updated_at=now,
            ),
            Enrollment(
                id=uuid.uuid4(),
                school_id=school.id,
                student_id=hidden.id,
                section_id=other.id,
                started_on=date(2026, 4, 1),
                created_at=now,
                updated_at=now,
            ),
            TeacherAssignment(
                id=uuid.uuid4(),
                school_id=school.id,
                user_id=teacher.id,
                section_id=assigned.id,
                created_at=now,
            ),
        ]
    )
    db.commit()

    client = TestClient(app)
    _login(client, teacher.email)
    allowed = client.get(f"/api/v1/sections/{assigned.id}/students")
    assert allowed.status_code == 200
    denied = client.get(f"/api/v1/sections/{other.id}/students")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


MATRIX = [
    (
        "view_students",
        "GET",
        "/api/v1/students",
        None,
        {"admin": 200, "teacher": 200, "accountant": 200},
    ),
    (
        "edit_students",
        "POST",
        "/api/v1/students",
        {"admission_no": "MX-1", "first_name": "Matrix", "last_name": "Student"},
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "import_students",
        "POST",
        "/api/v1/students/import",
        None,
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "manage_sections",
        "POST",
        "/api/v1/sections",
        {"academic_year": "2026", "grade_label": "8", "name": "M"},
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
    (
        "manage_subjects",
        "POST",
        "/api/v1/subjects",
        {"name": "History"},
        {"admin": 200, "teacher": 403, "accountant": 403},
    ),
]


@pytest.mark.parametrize("role", ["admin", "teacher", "accountant"])
@pytest.mark.parametrize(("name", "method", "path", "body", "expected"), MATRIX)
def test_m4_permission_matrix_row(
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
    _login(client, user.email)
    headers = {}
    if method != "GET":
        headers["X-CSRF-Token"] = client.cookies["csrf_token"]
    if name == "import_students":
        if role == "admin":
            section = client.post(
                "/api/v1/sections",
                headers=headers,
                json={"academic_year": "2026", "grade_label": "5", "name": "A"},
            )
            assert section.status_code == 200
        response = client.post(
            path,
            headers=headers,
            files={"file": ("students.csv", CSV.encode("utf-8"), "text/csv")},
        )
    elif name == "edit_students" and body is not None:
        payload = {**body, "admission_no": f"MX-{uuid.uuid4().hex[:8]}"}
        response = client.request(method, path, headers=headers, json=payload)
    elif name == "manage_sections" and body is not None:
        payload = {**body, "name": f"M-{uuid.uuid4().hex[:6]}"}
        response = client.request(method, path, headers=headers, json=payload)
    elif name == "manage_subjects" and body is not None:
        payload = {**body, "name": f"History-{uuid.uuid4().hex[:6]}"}
        response = client.request(method, path, headers=headers, json=payload)
    else:
        response = client.request(method, path, headers=headers, json=body)
    assert response.status_code == expected[role], name
    if expected[role] == 403:
        assert response.json()["error"]["code"] == "forbidden"


def test_enrollment_and_assignment_matrix_rows(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    teacher = _make_user(db, school, "teacher")
    accountant = _make_user(db, school, "accountant")
    admin_client = TestClient(app)
    _login(admin_client, admin.email)
    section = admin_client.post(
        "/api/v1/sections",
        headers=_csrf(admin_client),
        json={"academic_year": "2026", "grade_label": "7", "name": "A"},
    ).json()
    student = admin_client.post(
        "/api/v1/students",
        headers=_csrf(admin_client),
        json={"admission_no": "EN-1", "first_name": "En", "last_name": "Roll"},
    ).json()

    for user, expected in ((teacher, 403), (accountant, 403), (admin, 200)):
        client = TestClient(app)
        _login(client, user.email)
        enrolled = client.post(
            f"/api/v1/sections/{section['id']}/enrollments",
            headers=_csrf(client),
            json={"student_id": student["id"]},
        )
        if user is admin:
            assert enrolled.status_code == 200
        else:
            assert enrolled.status_code == expected
            assigned = client.post(
                "/api/v1/teacher-assignments",
                headers=_csrf(client),
                json={"user_id": str(teacher.id), "section_id": section["id"]},
            )
            assert assigned.status_code == 403

    assigned = admin_client.post(
        "/api/v1/teacher-assignments",
        headers=_csrf(admin_client),
        json={"user_id": str(teacher.id), "section_id": section["id"]},
    )
    assert assigned.status_code == 200
