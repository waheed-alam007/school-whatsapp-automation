from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import Principal, not_found_if_other_school
from app.core.errors import AppError
from app.modules.auth.permissions import load_teacher_assignments, teacher_has_section_scope
from app.modules.students.models import Enrollment, Student


def require_student_reader(principal: Principal) -> None:
    if principal.role not in {"admin", "teacher", "accountant"}:
        raise AppError("forbidden", "Forbidden")


def open_enrollment(
    session: Session, *, school_id: uuid.UUID, student_id: uuid.UUID
) -> Enrollment | None:
    return session.scalar(
        select(Enrollment).where(
            Enrollment.school_id == school_id,
            Enrollment.student_id == student_id,
            Enrollment.ended_on.is_(None),
        )
    )


def assigned_section_ids(session: Session, principal: Principal) -> list[uuid.UUID]:
    assignments = load_teacher_assignments(
        session, school_id=principal.school_id, user_id=principal.user_id
    )
    return list({assignment.section_id for assignment in assignments})


def require_student_visible(session: Session, principal: Principal, student: Student) -> None:
    require_student_reader(principal)
    not_found_if_other_school(student.school_id, principal)
    if principal.role in {"admin", "accountant"}:
        return
    enrollment = open_enrollment(
        session, school_id=principal.school_id, student_id=student.id
    )
    if enrollment is None:
        raise AppError("forbidden", "Forbidden")
    assignments = load_teacher_assignments(
        session, school_id=principal.school_id, user_id=principal.user_id
    )
    if not teacher_has_section_scope(assignments, enrollment.section_id):
        raise AppError("forbidden", "Forbidden")


def load_student(session: Session, principal: Principal, student_id: uuid.UUID) -> Student:
    student = session.get(Student, student_id)
    if student is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(student.school_id, principal)
    return student
