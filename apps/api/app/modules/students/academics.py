from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import insert_audit
from app.core.context import Principal, not_found_if_other_school
from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.auth.models import User
from app.modules.auth.permissions import require_admin, require_section_scope
from app.modules.students.access import load_student
from app.modules.students.models import Enrollment, Section, Student, Subject, TeacherAssignment
from app.modules.students.schemas import (
    EnrollmentCreateRequest,
    EnrollmentDetailOut,
    SectionCreateRequest,
    SectionListOut,
    SectionOut,
    SectionPatchRequest,
    StudentListOut,
    SubjectCreateRequest,
    SubjectListOut,
    SubjectOut,
    SubjectPatchRequest,
    TeacherAssignmentCreateRequest,
    TeacherAssignmentListOut,
    TeacherAssignmentOut,
)
from app.modules.students.service import student_to_out


def _require_staff(principal: Principal) -> None:
    if principal.role not in {"admin", "teacher", "accountant"}:
        raise AppError("forbidden", "Forbidden")


def section_to_out(section: Section) -> SectionOut:
    return SectionOut(
        id=section.id,
        academic_year=section.academic_year,
        grade_label=section.grade_label,
        name=section.name,
    )


def subject_to_out(subject: Subject) -> SubjectOut:
    return SubjectOut(id=subject.id, name=subject.name)


def assignment_to_out(row: TeacherAssignment) -> TeacherAssignmentOut:
    return TeacherAssignmentOut(
        id=row.id,
        user_id=row.user_id,
        section_id=row.section_id,
        subject_id=row.subject_id,
    )


def load_section(session: Session, principal: Principal, section_id: uuid.UUID) -> Section:
    section = session.get(Section, section_id)
    if section is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(section.school_id, principal)
    return section


def load_subject(session: Session, principal: Principal, subject_id: uuid.UUID) -> Subject:
    subject = session.get(Subject, subject_id)
    if subject is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(subject.school_id, principal)
    return subject


def list_sections(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> SectionListOut:
    _require_staff(principal)
    rows = list(
        session.scalars(
            select(Section)
            .where(Section.school_id == principal.school_id)
            .order_by(Section.academic_year.asc(), Section.grade_label.asc(), Section.name.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return SectionListOut(
        items=[section_to_out(row) for row in rows], limit=limit, offset=offset
    )


def create_section(
    session: Session,
    principal: Principal,
    payload: SectionCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> SectionOut:
    require_admin(principal)
    now = utcnow()
    section = Section(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        academic_year=payload.academic_year.strip(),
        grade_label=payload.grade_label.strip(),
        name=payload.name.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(section)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Section already exists") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="section.create",
        entity_type="section",
        entity_id=section.id,
        metadata={"fields": ["academic_year", "grade_label", "name"]},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(section)
    return section_to_out(section)


def patch_section(
    session: Session,
    principal: Principal,
    section_id: uuid.UUID,
    payload: SectionPatchRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> SectionOut:
    require_admin(principal)
    section = load_section(session, principal, section_id)
    changed: list[str] = []
    if payload.academic_year is not None:
        section.academic_year = payload.academic_year.strip()
        changed.append("academic_year")
    if payload.grade_label is not None:
        section.grade_label = payload.grade_label.strip()
        changed.append("grade_label")
    if payload.name is not None:
        section.name = payload.name.strip()
        changed.append("name")
    section.updated_at = utcnow()
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Section already exists") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="section.patch",
        entity_type="section",
        entity_id=section.id,
        metadata={"fields": changed},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(section)
    return section_to_out(section)


def list_section_students(
    session: Session,
    principal: Principal,
    section_id: uuid.UUID,
    *,
    limit: int,
    offset: int,
) -> StudentListOut:
    section = load_section(session, principal, section_id)
    if principal.role == "teacher":
        require_section_scope(session, principal, section.id)
    elif principal.role not in {"admin", "accountant"}:
        raise AppError("forbidden", "Forbidden")
    rows = list(
        session.scalars(
            select(Student)
            .join(
                Enrollment,
                (Enrollment.school_id == Student.school_id)
                & (Enrollment.student_id == Student.id)
                & (Enrollment.ended_on.is_(None)),
            )
            .where(
                Student.school_id == principal.school_id,
                Enrollment.section_id == section.id,
            )
            .order_by(Student.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return StudentListOut(
        items=[student_to_out(session, row) for row in rows],
        limit=limit,
        offset=offset,
    )


def create_enrollment(
    session: Session,
    principal: Principal,
    section_id: uuid.UUID,
    payload: EnrollmentCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> EnrollmentDetailOut:
    require_admin(principal)
    section = load_section(session, principal, section_id)
    student = load_student(session, principal, payload.student_id)
    now = utcnow()
    enrollment = Enrollment(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        student_id=student.id,
        section_id=section.id,
        started_on=payload.started_on or date.today(),
        created_at=now,
        updated_at=now,
    )
    session.add(enrollment)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Student already has an open enrollment") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="enrollment.create",
        entity_type="enrollment",
        entity_id=enrollment.id,
        metadata={
            "student_id": str(student.id),
            "section_id": str(section.id),
            "fields": ["student_id", "section_id", "started_on"],
        },
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(enrollment)
    return EnrollmentDetailOut(
        id=enrollment.id,
        student_id=enrollment.student_id,
        section_id=enrollment.section_id,
        started_on=enrollment.started_on,
        ended_on=enrollment.ended_on,
    )


def list_subjects(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> SubjectListOut:
    _require_staff(principal)
    rows = list(
        session.scalars(
            select(Subject)
            .where(Subject.school_id == principal.school_id)
            .order_by(Subject.name.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return SubjectListOut(
        items=[subject_to_out(row) for row in rows], limit=limit, offset=offset
    )


def create_subject(
    session: Session,
    principal: Principal,
    payload: SubjectCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> SubjectOut:
    require_admin(principal)
    now = utcnow()
    subject = Subject(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        name=payload.name.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(subject)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Subject already exists") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="subject.create",
        entity_type="subject",
        entity_id=subject.id,
        metadata={"fields": ["name"]},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(subject)
    return subject_to_out(subject)


def patch_subject(
    session: Session,
    principal: Principal,
    subject_id: uuid.UUID,
    payload: SubjectPatchRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> SubjectOut:
    require_admin(principal)
    subject = load_subject(session, principal, subject_id)
    changed: list[str] = []
    if payload.name is not None:
        subject.name = payload.name.strip()
        changed.append("name")
    subject.updated_at = utcnow()
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Subject already exists") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="subject.patch",
        entity_type="subject",
        entity_id=subject.id,
        metadata={"fields": changed},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(subject)
    return subject_to_out(subject)


def list_assignments(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> TeacherAssignmentListOut:
    require_admin(principal)
    rows = list(
        session.scalars(
            select(TeacherAssignment)
            .where(TeacherAssignment.school_id == principal.school_id)
            .order_by(TeacherAssignment.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return TeacherAssignmentListOut(
        items=[assignment_to_out(row) for row in rows],
        limit=limit,
        offset=offset,
    )


def create_assignment(
    session: Session,
    principal: Principal,
    payload: TeacherAssignmentCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> TeacherAssignmentOut:
    require_admin(principal)
    user = session.get(User, payload.user_id)
    if user is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(user.school_id, principal)
    if user.role != "teacher":
        raise AppError("validation_error", "Assigned user must have role teacher")
    section = load_section(session, principal, payload.section_id)
    if payload.subject_id is not None:
        load_subject(session, principal, payload.subject_id)
    assignment = TeacherAssignment(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        user_id=user.id,
        section_id=section.id,
        subject_id=payload.subject_id,
        created_at=utcnow(),
    )
    session.add(assignment)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Teacher assignment already exists") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="teacher_assignment.create",
        entity_type="teacher_assignment",
        entity_id=assignment.id,
        metadata={
            "user_id": str(user.id),
            "section_id": str(section.id),
            "fields": ["user_id", "section_id", "subject_id"],
        },
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(assignment)
    return assignment_to_out(assignment)


def delete_assignment(
    session: Session,
    principal: Principal,
    assignment_id: uuid.UUID,
    *,
    ip: str | None,
    request_id: str | None,
) -> TeacherAssignmentOut:
    require_admin(principal)
    assignment = session.get(TeacherAssignment, assignment_id)
    if assignment is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(assignment.school_id, principal)
    out = assignment_to_out(assignment)
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="teacher_assignment.delete",
        entity_type="teacher_assignment",
        entity_id=assignment.id,
        metadata={"fields": ["id"]},
        ip=ip,
        request_id=request_id,
    )
    session.delete(assignment)
    session.commit()
    return out
