from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class StudentCreateRequest(BaseModel):
    admission_no: str = Field(min_length=1)
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    date_of_birth: date | None = None
    gender: str | None = None
    status: str = "active"
    school_id: uuid.UUID | None = None


class StudentPatchRequest(BaseModel):
    admission_no: str | None = Field(default=None, min_length=1)
    first_name: str | None = Field(default=None, min_length=1)
    last_name: str | None = Field(default=None, min_length=1)
    date_of_birth: date | None = None
    gender: str | None = None
    status: str | None = None
    school_id: uuid.UUID | None = None


class EnrollmentOut(BaseModel):
    id: uuid.UUID
    section_id: uuid.UUID
    started_on: date
    ended_on: date | None


class StudentOut(BaseModel):
    id: uuid.UUID
    admission_no: str
    first_name: str
    last_name: str
    date_of_birth: date | None
    gender: str | None
    status: str
    enrollment: EnrollmentOut | None = None


class StudentListOut(BaseModel):
    items: list[StudentOut]
    limit: int
    offset: int


class GuardianCreateRequest(BaseModel):
    full_name: str = Field(min_length=1)
    phone_e164: str = Field(min_length=8)
    relationship: str = Field(min_length=1)
    is_primary: bool = False
    whatsapp_consent: bool = False
    school_id: uuid.UUID | None = None


class GuardianPatchRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1)
    phone_e164: str | None = Field(default=None, min_length=8)
    relationship: str | None = Field(default=None, min_length=1)
    is_primary: bool | None = None
    whatsapp_consent: bool | None = None
    school_id: uuid.UUID | None = None


class GuardianOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    full_name: str
    phone_e164: str
    relationship: str
    is_primary: bool
    whatsapp_opt_in_at: datetime | None


class GuardianListOut(BaseModel):
    items: list[GuardianOut]
    limit: int
    offset: int


class SectionCreateRequest(BaseModel):
    academic_year: str = Field(min_length=1)
    grade_label: str = Field(min_length=1)
    name: str = Field(min_length=1)
    school_id: uuid.UUID | None = None


class SectionPatchRequest(BaseModel):
    academic_year: str | None = Field(default=None, min_length=1)
    grade_label: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1)
    school_id: uuid.UUID | None = None


class SectionOut(BaseModel):
    id: uuid.UUID
    academic_year: str
    grade_label: str
    name: str


class SectionListOut(BaseModel):
    items: list[SectionOut]
    limit: int
    offset: int


class SubjectCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    school_id: uuid.UUID | None = None


class SubjectPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    school_id: uuid.UUID | None = None


class SubjectOut(BaseModel):
    id: uuid.UUID
    name: str


class SubjectListOut(BaseModel):
    items: list[SubjectOut]
    limit: int
    offset: int


class EnrollmentCreateRequest(BaseModel):
    student_id: uuid.UUID
    started_on: date | None = None
    school_id: uuid.UUID | None = None


class EnrollmentDetailOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    section_id: uuid.UUID
    started_on: date
    ended_on: date | None


class TeacherAssignmentCreateRequest(BaseModel):
    user_id: uuid.UUID
    section_id: uuid.UUID
    subject_id: uuid.UUID | None = None
    school_id: uuid.UUID | None = None


class TeacherAssignmentOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    section_id: uuid.UUID
    subject_id: uuid.UUID | None


class TeacherAssignmentListOut(BaseModel):
    items: list[TeacherAssignmentOut]
    limit: int
    offset: int


class ImportRejectedRow(BaseModel):
    row: int
    errors: list[str]


class ImportReportOut(BaseModel):
    accepted_count: int
    rejected_count: int
    rejected: list[ImportRejectedRow]
    dry_run: bool
