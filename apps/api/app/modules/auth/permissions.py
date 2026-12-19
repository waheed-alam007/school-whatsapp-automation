from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.context import Principal
from app.core.errors import AppError

ROLES = frozenset({"admin", "teacher", "accountant"})


@dataclass(frozen=True)
class TeacherAssignment:
    section_id: uuid.UUID
    subject_id: uuid.UUID | None


def require_roles(principal: Principal, *roles: str) -> None:
    if principal.role not in roles:
        raise AppError("forbidden", "Forbidden")


def require_admin(principal: Principal) -> None:
    require_roles(principal, "admin")


def load_teacher_assignments(
    session: Session, *, school_id: uuid.UUID, user_id: uuid.UUID
) -> list[TeacherAssignment]:
    """Read assignment rows when M4 has created the table. Until then there are none."""
    bind = session.get_bind()
    if bind is None or not inspect(bind).has_table("teacher_assignments"):
        return []
    rows = session.execute(
        text(
            """
            SELECT section_id, subject_id
            FROM teacher_assignments
            WHERE school_id = :school_id AND user_id = :user_id
            """
        ),
        {"school_id": school_id, "user_id": user_id},
    )
    return [
        TeacherAssignment(section_id=row.section_id, subject_id=row.subject_id) for row in rows
    ]


def teacher_has_section_scope(
    assignments: list[TeacherAssignment], section_id: uuid.UUID
) -> bool:
    return any(assignment.section_id == section_id for assignment in assignments)


def teacher_has_subject_scope(
    assignments: list[TeacherAssignment],
    *,
    section_id: uuid.UUID,
    subject_id: uuid.UUID,
) -> bool:
    for assignment in assignments:
        if assignment.section_id != section_id:
            continue
        if assignment.subject_id is None or assignment.subject_id == subject_id:
            return True
    return False


def has_section_scope(
    session: Session, principal: Principal, section_id: uuid.UUID
) -> bool:
    if principal.role == "admin":
        return True
    if principal.role != "teacher":
        return False
    assignments = load_teacher_assignments(
        session, school_id=principal.school_id, user_id=principal.user_id
    )
    return teacher_has_section_scope(assignments, section_id)


def has_subject_scope(
    session: Session,
    principal: Principal,
    *,
    section_id: uuid.UUID,
    subject_id: uuid.UUID,
) -> bool:
    if principal.role == "admin":
        return True
    if principal.role != "teacher":
        return False
    assignments = load_teacher_assignments(
        session, school_id=principal.school_id, user_id=principal.user_id
    )
    return teacher_has_subject_scope(
        assignments, section_id=section_id, subject_id=subject_id
    )


def require_section_scope(
    session: Session, principal: Principal, section_id: uuid.UUID
) -> None:
    if not has_section_scope(session, principal, section_id):
        raise AppError("forbidden", "Forbidden")


def require_subject_scope(
    session: Session,
    principal: Principal,
    *,
    section_id: uuid.UUID,
    subject_id: uuid.UUID,
) -> None:
    if not has_subject_scope(
        session, principal, section_id=section_id, subject_id=subject_id
    ):
        raise AppError("forbidden", "Forbidden")
