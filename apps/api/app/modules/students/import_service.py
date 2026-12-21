from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import insert_audit
from app.core.context import Principal
from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.auth.permissions import require_admin
from app.modules.students.models import Enrollment, Guardian, Section, Student
from app.modules.students.phones import E164
from app.modules.students.schemas import ImportRejectedRow, ImportReportOut

REQUIRED_COLUMNS = (
    "admission_no",
    "first_name",
    "last_name",
    "guardian_full_name",
    "guardian_phone_e164",
    "guardian_relationship",
    "academic_year",
    "grade_label",
    "section_name",
)
OPTIONAL_COLUMNS = ("date_of_birth", "gender")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _read_csv(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise AppError("validation_error", "Import file has no header row")
    rows: list[dict[str, str]] = []
    for raw in reader:
        rows.append({(key or "").strip(): _cell(value) for key, value in raw.items()})
    return rows


def _read_xlsx(content: bytes) -> list[dict[str, str]]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration as exc:
        raise AppError("validation_error", "Import file has no header row") from exc
    headers = [_cell(value) for value in header_row]
    rows: list[dict[str, str]] = []
    for raw in rows_iter:
        if raw is None or all(value is None or str(value).strip() == "" for value in raw):
            continue
        item = {
            headers[index]: _cell(raw[index] if index < len(raw) else "")
            for index in range(len(headers))
            if headers[index]
        }
        rows.append(item)
    return rows


def parse_import_file(filename: str, content: bytes) -> list[dict[str, str]]:
    lowered = filename.lower()
    if lowered.endswith(".csv"):
        return _read_csv(content)
    if lowered.endswith(".xlsx"):
        return _read_xlsx(content)
    raise AppError("validation_error", "Import file must be .xlsx or .csv")


def _parse_dob(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("validation_error", "date_of_birth must be YYYY-MM-DD") from exc


def _section_for_row(
    session: Session, school_id: uuid.UUID, row: dict[str, str]
) -> Section | None:
    return session.scalar(
        select(Section).where(
            Section.school_id == school_id,
            Section.academic_year == row["academic_year"],
            Section.grade_label == row["grade_label"],
            Section.name == row["section_name"],
        )
    )


def _validate_rows(
    session: Session, school_id: uuid.UUID, rows: list[dict[str, str]]
) -> tuple[list[tuple[int, dict[str, str], Section, date | None]], list[ImportRejectedRow]]:
    accepted: list[tuple[int, dict[str, str], Section, date | None]] = []
    rejected: list[ImportRejectedRow] = []
    seen: set[str] = set()
    for index, row in enumerate(rows, start=2):
        errors: list[str] = []
        for column in REQUIRED_COLUMNS:
            if not row.get(column):
                errors.append(f"missing field: {column}")
        phone = row.get("guardian_phone_e164", "")
        if phone and not E164.match(phone):
            errors.append("invalid phone")
        admission_no = row.get("admission_no", "")
        if admission_no:
            if admission_no in seen:
                errors.append("duplicate admission_no in the file")
            else:
                seen.add(admission_no)
        dob: date | None = None
        if row.get("date_of_birth"):
            try:
                dob = _parse_dob(row["date_of_birth"])
            except AppError:
                errors.append("invalid date_of_birth")
        section = None
        if not errors:
            section = _section_for_row(session, school_id, row)
            if section is None:
                errors.append("unknown section")
        if errors:
            rejected.append(ImportRejectedRow(row=index, errors=errors))
            continue
        assert section is not None
        accepted.append((index, row, section, dob))
    return accepted, rejected


def _upsert_row(
    session: Session,
    *,
    school_id: uuid.UUID,
    row: dict[str, str],
    section: Section,
    dob: date | None,
) -> None:
    now = utcnow()
    student = session.scalar(
        select(Student).where(
            Student.school_id == school_id,
            Student.admission_no == row["admission_no"],
        )
    )
    if student is None:
        student = Student(
            id=uuid.uuid4(),
            school_id=school_id,
            admission_no=row["admission_no"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            date_of_birth=dob,
            gender=row.get("gender") or None,
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(student)
        session.flush()
    else:
        student.first_name = row["first_name"]
        student.last_name = row["last_name"]
        student.date_of_birth = dob
        student.gender = row.get("gender") or None
        student.updated_at = now

    guardian = session.scalar(
        select(Guardian).where(
            Guardian.school_id == school_id,
            Guardian.student_id == student.id,
            Guardian.is_primary.is_(True),
        )
    )
    if guardian is None:
        guardian = Guardian(
            id=uuid.uuid4(),
            school_id=school_id,
            student_id=student.id,
            full_name=row["guardian_full_name"],
            phone_e164=row["guardian_phone_e164"],
            relationship=row["guardian_relationship"],
            is_primary=True,
            whatsapp_opt_in_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(guardian)
    else:
        guardian.full_name = row["guardian_full_name"]
        guardian.phone_e164 = row["guardian_phone_e164"]
        guardian.relationship = row["guardian_relationship"]
        if guardian.whatsapp_opt_in_at is None:
            guardian.whatsapp_opt_in_at = now
        guardian.updated_at = now

    enrollment = session.scalar(
        select(Enrollment).where(
            Enrollment.school_id == school_id,
            Enrollment.student_id == student.id,
            Enrollment.ended_on.is_(None),
        )
    )
    if enrollment is None:
        session.add(
            Enrollment(
                id=uuid.uuid4(),
                school_id=school_id,
                student_id=student.id,
                section_id=section.id,
                started_on=date.today(),
                created_at=now,
                updated_at=now,
            )
        )
    else:
        enrollment.section_id = section.id
        enrollment.updated_at = now
    session.flush()


def import_students(
    session: Session,
    principal: Principal,
    *,
    filename: str,
    content: bytes,
    dry_run: bool,
    ip: str | None,
    request_id: str | None,
) -> ImportReportOut:
    require_admin(principal)
    rows = parse_import_file(filename, content)
    accepted, rejected = _validate_rows(session, principal.school_id, rows)
    report = ImportReportOut(
        accepted_count=len(accepted),
        rejected_count=len(rejected),
        rejected=rejected,
        dry_run=dry_run,
    )
    if dry_run:
        return report
    for _index, row, section, dob in accepted:
        _upsert_row(
            session,
            school_id=principal.school_id,
            row=row,
            section=section,
            dob=dob,
        )
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="student.import",
        entity_type="student_import",
        entity_id=uuid.uuid4(),
        metadata={
            "accepted_count": report.accepted_count,
            "rejected_count": report.rejected_count,
            "fields": ["accepted_count", "rejected_count"],
        },
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    return report
