from __future__ import annotations

import uuid

import pytest
from app.core.context import Principal
from app.core.errors import AppError
from app.modules.auth.permissions import (
    TeacherAssignment,
    has_section_scope,
    has_subject_scope,
    require_admin,
    require_roles,
    teacher_has_section_scope,
    teacher_has_subject_scope,
)


def _principal(role: str) -> Principal:
    return Principal(
        user_id=uuid.uuid4(),
        school_id=uuid.uuid4(),
        role=role,
        email=f"{role}@example.test",
        full_name=role,
    )


def test_admin_is_allowed_and_teacher_and_accountant_are_denied_for_admin_actions() -> None:
    require_admin(_principal("admin"))
    with pytest.raises(AppError) as teacher_error:
        require_admin(_principal("teacher"))
    with pytest.raises(AppError) as accountant_error:
        require_admin(_principal("accountant"))
    assert teacher_error.value.code == "forbidden"
    assert accountant_error.value.code == "forbidden"


def test_require_roles_allows_listed_roles_only() -> None:
    require_roles(_principal("teacher"), "admin", "teacher")
    with pytest.raises(AppError) as error:
        require_roles(_principal("accountant"), "admin", "teacher")
    assert error.value.code == "forbidden"


def test_teacher_scope_helper_answers_section_and_subject_scope() -> None:
    section_id = uuid.uuid4()
    other_section = uuid.uuid4()
    subject_id = uuid.uuid4()
    other_subject = uuid.uuid4()
    assignments = [
        TeacherAssignment(section_id=section_id, subject_id=subject_id),
        TeacherAssignment(section_id=other_section, subject_id=None),
    ]
    assert teacher_has_section_scope(assignments, section_id) is True
    assert teacher_has_section_scope(assignments, uuid.uuid4()) is False
    assert teacher_has_subject_scope(
        assignments, section_id=section_id, subject_id=subject_id
    )
    assert (
        teacher_has_subject_scope(assignments, section_id=section_id, subject_id=other_subject)
        is False
    )
    assert teacher_has_subject_scope(
        assignments, section_id=other_section, subject_id=other_subject
    )


def test_admin_is_not_limited_to_assignment_rows() -> None:
    class _Session:
        def get_bind(self) -> None:
            return None

    principal = _principal("admin")
    assert has_section_scope(_Session(), principal, uuid.uuid4()) is True  # type: ignore[arg-type]
    assert (
        has_subject_scope(
            _Session(),  # type: ignore[arg-type]
            principal,
            section_id=uuid.uuid4(),
            subject_id=uuid.uuid4(),
        )
        is True
    )


def test_accountant_has_no_section_scope() -> None:
    class _Session:
        def get_bind(self) -> None:
            return None

    principal = _principal("accountant")
    assert has_section_scope(_Session(), principal, uuid.uuid4()) is False  # type: ignore[arg-type]
    assert (
        has_subject_scope(
            _Session(),  # type: ignore[arg-type]
            principal,
            section_id=uuid.uuid4(),
            subject_id=uuid.uuid4(),
        )
        is False
    )


def test_teacher_without_assignment_rows_is_out_of_scope() -> None:
    class _Session:
        def get_bind(self) -> None:
            return None

    principal = _principal("teacher")
    assert has_section_scope(_Session(), principal, uuid.uuid4()) is False  # type: ignore[arg-type]
