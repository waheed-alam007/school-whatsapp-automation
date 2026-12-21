from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime

from app.core.passwords import hash_password
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, User
from app.modules.students.models import Enrollment, Guardian, Student
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"
HEADER = (
    "admission_no,first_name,last_name,guardian_full_name,guardian_phone_e164,"
    "guardian_relationship,academic_year,grade_label,section_name,date_of_birth,gender"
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


def _csv_bytes(rows: list[str]) -> bytes:
    return ("\n".join([HEADER, *rows]) + "\n").encode("utf-8")


def _xlsx_bytes(rows: list[list[str]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(HEADER.split(","))
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _seed_section(client: TestClient) -> None:
    created = client.post(
        "/api/v1/sections",
        headers=_csrf(client),
        json={"academic_year": "2026", "grade_label": "5", "name": "A"},
    )
    assert created.status_code == 200


def test_import_is_admin_only(db: Session, school: School) -> None:
    teacher = _make_user(db, school, "teacher")
    accountant = _make_user(db, school, "accountant")
    payload = _csv_bytes(["ADM-1,Ali,Khan,Nadia,+923001234567,mother,2026,5,A,,"])
    for user in (teacher, accountant):
        client = TestClient(app)
        _login(client, user.email)
        denied = client.post(
            "/api/v1/students/import",
            headers=_csrf(client),
            files={"file": ("students.csv", payload, "text/csv")},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"


def test_dry_run_report_and_commit_upsert(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    _seed_section(client)
    mixed = _csv_bytes(
        [
            "ADM-20,Ali,Khan,Nadia,+923001234567,mother,2026,5,A,2015-01-02,male",
            "ADM-21,Sara,Ali,Omar,0300,father,2026,5,A,,",
            ",Missing,Name,Parent,+923001111111,mother,2026,5,A,,",
            "ADM-22,Unknown,Section,Parent,+923002222222,mother,2026,5,Z,,",
            "ADM-20,Dup,Row,Parent,+923003333333,mother,2026,5,A,,",
        ]
    )
    dry = client.post(
        "/api/v1/students/import?dry_run=true",
        headers=_csrf(client),
        files={"file": ("students.csv", mixed, "text/csv")},
    )
    assert dry.status_code == 200
    report = dry.json()
    assert report["dry_run"] is True
    assert report["accepted_count"] == 1
    assert report["rejected_count"] == 4
    assert all("errors" in row and row["errors"] for row in report["rejected"])
    db.expire_all()
    student_count = db.scalar(
        select(func.count()).select_from(Student).where(Student.school_id == school.id)
    )
    assert student_count == 0
    assert (
        db.scalar(select(func.count()).select_from(Guardian).where(Guardian.school_id == school.id))
        == 0
    )
    assert (
        db.scalar(
            select(func.count()).select_from(Enrollment).where(Enrollment.school_id == school.id)
        )
        == 0
    )

    committed = client.post(
        "/api/v1/students/import",
        headers=_csrf(client),
        files={"file": ("students.csv", mixed, "text/csv")},
        data={"dry_run": "false"},
    )
    assert committed.status_code == 200
    body = committed.json()
    assert body["accepted_count"] == 1
    assert body["rejected_count"] == 4
    db.expire_all()
    students = list(db.scalars(select(Student).where(Student.school_id == school.id)))
    assert len(students) == 1
    assert students[0].admission_no == "ADM-20"
    assert students[0].first_name == "Ali"

    updated = _csv_bytes(
        ["ADM-20,Aliya,Khan,Nadia Ahmed,+923001234567,mother,2026,5,A,2015-01-02,female"]
    )
    second = client.post(
        "/api/v1/students/import",
        headers=_csrf(client),
        files={"file": ("students.csv", updated, "text/csv")},
    )
    assert second.status_code == 200
    db.expire_all()
    students = list(db.scalars(select(Student).where(Student.school_id == school.id)))
    assert len(students) == 1
    assert students[0].first_name == "Aliya"
    guardian = db.scalar(select(Guardian).where(Guardian.student_id == students[0].id))
    assert guardian is not None
    assert guardian.full_name == "Nadia Ahmed"

    again = client.post(
        "/api/v1/students/import",
        headers=_csrf(client),
        files={"file": ("students.csv", updated, "text/csv")},
    )
    assert again.status_code == 200
    db.expire_all()
    assert (
        db.scalar(select(func.count()).select_from(Student).where(Student.school_id == school.id))
        == 1
    )
    audits = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.school_id == school.id, AuditLog.action == "student.import"
            )
        )
    )
    assert len(audits) >= 1


def test_xlsx_import_accepts_valid_row(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    _seed_section(client)
    content = _xlsx_bytes(
        [["ADM-30", "Hina", "Raza", "Sana", "+923004444444", "mother", "2026", "5", "A", "", ""]]
    )
    response = client.post(
        "/api/v1/students/import",
        headers=_csrf(client),
        files={
            "file": (
                "students.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200
    assert response.json()["accepted_count"] == 1
    db.expire_all()
    student = db.scalar(select(Student).where(Student.admission_no == "ADM-30"))
    assert student is not None
