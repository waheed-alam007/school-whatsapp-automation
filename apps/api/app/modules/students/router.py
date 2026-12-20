from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.db import get_session
from app.core.errors import AppError
from app.modules.students.import_service import import_students
from app.modules.students.schemas import (
    GuardianCreateRequest,
    GuardianListOut,
    GuardianOut,
    GuardianPatchRequest,
    ImportReportOut,
    StudentCreateRequest,
    StudentListOut,
    StudentOut,
    StudentPatchRequest,
)
from app.modules.students.service import (
    create_guardian,
    create_student,
    get_student,
    list_guardians,
    list_students,
    patch_guardian,
    patch_student,
)

students_router = APIRouter(prefix="/api/v1/students", tags=["students"])
guardians_router = APIRouter(prefix="/api/v1/guardians", tags=["guardians"])


def _client_ip(request: Request) -> str | None:
    if request.client and request.client.host:
        return request.client.host
    return None


@students_router.get("", response_model=StudentListOut)
def list_students_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> StudentListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_students(session, principal, limit=limit, offset=offset)


def _truthy(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


@students_router.post("/import", response_model=ImportReportOut)
async def import_students_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    file: Annotated[UploadFile, File()],
    dry_run: bool = Query(default=False),
    dry_run_form: Annotated[str | None, Form(alias="dry_run")] = None,
) -> ImportReportOut:
    principal = get_principal(request, session)
    filename = file.filename or ""
    content = await file.read()
    if not content:
        raise AppError("validation_error", "Import file is empty")
    return import_students(
        session,
        principal,
        filename=filename,
        content=content,
        dry_run=dry_run or _truthy(dry_run_form),
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@students_router.post("", response_model=StudentOut)
def create_student_endpoint(
    payload: StudentCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> StudentOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_student(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@students_router.get("/{student_id}", response_model=StudentOut)
def get_student_endpoint(
    student_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    school_id: uuid.UUID | None = None,
) -> StudentOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return get_student(session, principal, student_id)


@students_router.patch("/{student_id}", response_model=StudentOut)
def patch_student_endpoint(
    student_id: uuid.UUID,
    payload: StudentPatchRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> StudentOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return patch_student(
        session,
        principal,
        student_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@students_router.get("/{student_id}/guardians", response_model=GuardianListOut)
def list_guardians_endpoint(
    student_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> GuardianListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_guardians(session, principal, student_id, limit=limit, offset=offset)


@students_router.post("/{student_id}/guardians", response_model=GuardianOut)
def create_guardian_endpoint(
    student_id: uuid.UUID,
    payload: GuardianCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> GuardianOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return create_guardian(
        session,
        principal,
        student_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@guardians_router.patch("/{guardian_id}", response_model=GuardianOut)
def patch_guardian_endpoint(
    guardian_id: uuid.UUID,
    payload: GuardianPatchRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> GuardianOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return patch_guardian(
        session,
        principal,
        guardian_id,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
