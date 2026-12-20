from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import insert_audit
from app.core.context import Principal, not_found_if_other_school
from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.auth.permissions import require_admin
from app.modules.students.access import (
    assigned_section_ids,
    load_student,
    open_enrollment,
    require_student_reader,
    require_student_visible,
)
from app.modules.students.models import Enrollment, Guardian, Student
from app.modules.students.phones import require_e164
from app.modules.students.schemas import (
    EnrollmentOut,
    GuardianCreateRequest,
    GuardianListOut,
    GuardianOut,
    GuardianPatchRequest,
    StudentCreateRequest,
    StudentListOut,
    StudentOut,
    StudentPatchRequest,
)

ALLOWED_STATUSES = {"active", "withdrawn"}


def _enrollment_out(row: Enrollment | None) -> EnrollmentOut | None:
    if row is None:
        return None
    return EnrollmentOut(
        id=row.id,
        section_id=row.section_id,
        started_on=row.started_on,
        ended_on=row.ended_on,
    )


def student_to_out(session: Session, student: Student) -> StudentOut:
    enrollment = open_enrollment(
        session, school_id=student.school_id, student_id=student.id
    )
    return StudentOut(
        id=student.id,
        admission_no=student.admission_no,
        first_name=student.first_name,
        last_name=student.last_name,
        date_of_birth=student.date_of_birth,
        gender=student.gender,
        status=student.status,
        enrollment=_enrollment_out(enrollment),
    )


def guardian_to_out(guardian: Guardian) -> GuardianOut:
    return GuardianOut(
        id=guardian.id,
        student_id=guardian.student_id,
        full_name=guardian.full_name,
        phone_e164=guardian.phone_e164,
        relationship=guardian.relationship,
        is_primary=guardian.is_primary,
        whatsapp_opt_in_at=guardian.whatsapp_opt_in_at,
    )


def _validate_status(status: str) -> str:
    if status not in ALLOWED_STATUSES:
        raise AppError("validation_error", "Invalid student status")
    return status


def list_students(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> StudentListOut:
    require_student_reader(principal)
    query = select(Student).where(Student.school_id == principal.school_id)
    if principal.role == "teacher":
        section_ids = assigned_section_ids(session, principal)
        if not section_ids:
            return StudentListOut(items=[], limit=limit, offset=offset)
        query = (
            query.join(
                Enrollment,
                (Enrollment.school_id == Student.school_id)
                & (Enrollment.student_id == Student.id)
                & (Enrollment.ended_on.is_(None)),
            )
            .where(Enrollment.section_id.in_(section_ids))
        )
    rows = list(
        session.scalars(
            query.order_by(Student.created_at.asc()).limit(limit).offset(offset)
        )
    )
    return StudentListOut(
        items=[student_to_out(session, row) for row in rows],
        limit=limit,
        offset=offset,
    )


def get_student(session: Session, principal: Principal, student_id: uuid.UUID) -> StudentOut:
    student = load_student(session, principal, student_id)
    require_student_visible(session, principal, student)
    return student_to_out(session, student)


def create_student(
    session: Session,
    principal: Principal,
    payload: StudentCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> StudentOut:
    require_admin(principal)
    status = _validate_status(payload.status)
    now = utcnow()
    student = Student(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        admission_no=payload.admission_no.strip(),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        status=status,
        created_at=now,
        updated_at=now,
    )
    session.add(student)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Admission number is already in use") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="student.create",
        entity_type="student",
        entity_id=student.id,
        metadata={"admission_no": student.admission_no, "fields": ["admission_no", "first_name"]},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(student)
    return student_to_out(session, student)


def patch_student(
    session: Session,
    principal: Principal,
    student_id: uuid.UUID,
    payload: StudentPatchRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> StudentOut:
    require_admin(principal)
    student = load_student(session, principal, student_id)
    changed: list[str] = []
    if payload.admission_no is not None:
        student.admission_no = payload.admission_no.strip()
        changed.append("admission_no")
    if payload.first_name is not None:
        student.first_name = payload.first_name.strip()
        changed.append("first_name")
    if payload.last_name is not None:
        student.last_name = payload.last_name.strip()
        changed.append("last_name")
    if payload.date_of_birth is not None:
        student.date_of_birth = payload.date_of_birth
        changed.append("date_of_birth")
    if payload.gender is not None:
        student.gender = payload.gender
        changed.append("gender")
    if payload.status is not None:
        student.status = _validate_status(payload.status)
        changed.append("status")
    student.updated_at = utcnow()
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Admission number is already in use") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="student.patch",
        entity_type="student",
        entity_id=student.id,
        metadata={"fields": changed},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(student)
    return student_to_out(session, student)


def _clear_other_primaries(
    session: Session, *, school_id: uuid.UUID, student_id: uuid.UUID, keep_id: uuid.UUID | None
) -> None:
    rows = session.scalars(
        select(Guardian).where(
            Guardian.school_id == school_id,
            Guardian.student_id == student_id,
            Guardian.is_primary.is_(True),
        )
    )
    now = utcnow()
    for row in rows:
        if keep_id is not None and row.id == keep_id:
            continue
        row.is_primary = False
        row.updated_at = now


def list_guardians(
    session: Session,
    principal: Principal,
    student_id: uuid.UUID,
    *,
    limit: int,
    offset: int,
) -> GuardianListOut:
    student = load_student(session, principal, student_id)
    require_student_visible(session, principal, student)
    rows = list(
        session.scalars(
            select(Guardian)
            .where(
                Guardian.school_id == principal.school_id,
                Guardian.student_id == student.id,
            )
            .order_by(Guardian.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return GuardianListOut(
        items=[guardian_to_out(row) for row in rows],
        limit=limit,
        offset=offset,
    )


def create_guardian(
    session: Session,
    principal: Principal,
    student_id: uuid.UUID,
    payload: GuardianCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> GuardianOut:
    require_admin(principal)
    student = load_student(session, principal, student_id)
    phone = require_e164(payload.phone_e164)
    now = utcnow()
    if payload.is_primary:
        _clear_other_primaries(
            session, school_id=principal.school_id, student_id=student.id, keep_id=None
        )
    guardian = Guardian(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        student_id=student.id,
        full_name=payload.full_name.strip(),
        phone_e164=phone,
        relationship=payload.relationship.strip(),
        is_primary=payload.is_primary,
        whatsapp_opt_in_at=now if payload.whatsapp_consent else None,
        created_at=now,
        updated_at=now,
    )
    session.add(guardian)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Guardian phone is already recorded for this student") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="guardian.create",
        entity_type="guardian",
        entity_id=guardian.id,
        metadata={
            "student_id": str(student.id),
            "fields": ["full_name", "phone_e164", "relationship", "is_primary"],
        },
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(guardian)
    return guardian_to_out(guardian)


def patch_guardian(
    session: Session,
    principal: Principal,
    guardian_id: uuid.UUID,
    payload: GuardianPatchRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> GuardianOut:
    require_admin(principal)
    guardian = session.get(Guardian, guardian_id)
    if guardian is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(guardian.school_id, principal)
    changed: list[str] = []
    if payload.full_name is not None:
        guardian.full_name = payload.full_name.strip()
        changed.append("full_name")
    if payload.phone_e164 is not None:
        guardian.phone_e164 = require_e164(payload.phone_e164)
        changed.append("phone_e164")
    if payload.relationship is not None:
        guardian.relationship = payload.relationship.strip()
        changed.append("relationship")
    if payload.is_primary is not None:
        if payload.is_primary:
            _clear_other_primaries(
                session,
                school_id=principal.school_id,
                student_id=guardian.student_id,
                keep_id=guardian.id,
            )
        guardian.is_primary = payload.is_primary
        changed.append("is_primary")
    if payload.whatsapp_consent is True:
        guardian.whatsapp_opt_in_at = utcnow()
        changed.append("whatsapp_opt_in_at")
    guardian.updated_at = utcnow()
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Guardian phone is already recorded for this student") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="guardian.patch",
        entity_type="guardian",
        entity_id=guardian.id,
        metadata={"fields": changed},
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(guardian)
    return guardian_to_out(guardian)
