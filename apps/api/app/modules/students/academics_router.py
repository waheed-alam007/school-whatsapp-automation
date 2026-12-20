from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.db import get_session
from app.modules.students.academics import (
    create_assignment,
    create_enrollment,
    create_section,
    create_subject,
    delete_assignment,
    list_assignments,
    list_section_students,
    list_sections,
    list_subjects,
    patch_section,
    patch_subject,
)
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

sections_router = APIRouter(prefix="/api/v1/sections", tags=["sections"])
subjects_router = APIRouter(prefix="/api/v1/subjects", tags=["subjects"])
assignments_router = APIRouter(prefix="/api/v1/teacher-assignments", tags=["teacher-assignments"])


def _client_ip(request: Request) -> str | None:
    if request.client and request.client.host:
        return request.client.host
    return None


@sections_router.get("", response_model=SectionListOut)
def list_sections_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> SectionListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_sections(session, principal, limit=limit, offset=offset)


@sections_router.post("", response_model=SectionOut)
def create_section_endpoint(
    payload: SectionCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> SectionOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_section(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@sections_router.patch("/{section_id}", response_model=SectionOut)
def patch_section_endpoint(
    section_id: uuid.UUID,
    payload: SectionPatchRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> SectionOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return patch_section(
        session,
        principal,
        section_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@sections_router.get("/{section_id}/students", response_model=StudentListOut)
def list_section_students_endpoint(
    section_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> StudentListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_section_students(
        session, principal, section_id, limit=limit, offset=offset
    )


@sections_router.post("/{section_id}/enrollments", response_model=EnrollmentDetailOut)
def create_enrollment_endpoint(
    section_id: uuid.UUID,
    payload: EnrollmentCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> EnrollmentDetailOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_enrollment(
        session,
        principal,
        section_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@subjects_router.get("", response_model=SubjectListOut)
def list_subjects_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> SubjectListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_subjects(session, principal, limit=limit, offset=offset)


@subjects_router.post("", response_model=SubjectOut)
def create_subject_endpoint(
    payload: SubjectCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> SubjectOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_subject(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@subjects_router.patch("/{subject_id}", response_model=SubjectOut)
def patch_subject_endpoint(
    subject_id: uuid.UUID,
    payload: SubjectPatchRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> SubjectOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return patch_subject(
        session,
        principal,
        subject_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@assignments_router.get("", response_model=TeacherAssignmentListOut)
def list_assignments_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> TeacherAssignmentListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_assignments(session, principal, limit=limit, offset=offset)


@assignments_router.post("", response_model=TeacherAssignmentOut)
def create_assignment_endpoint(
    payload: TeacherAssignmentCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> TeacherAssignmentOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_assignment(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@assignments_router.delete("/{assignment_id}", response_model=TeacherAssignmentOut)
def delete_assignment_endpoint(
    assignment_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    school_id: uuid.UUID | None = None,
) -> TeacherAssignmentOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return delete_assignment(
        session,
        principal,
        assignment_id,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
