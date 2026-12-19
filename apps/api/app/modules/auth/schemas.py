from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)
    school_id: uuid.UUID | None = None


class SchoolOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    status: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    staff_phone_e164: str | None
    alert_on_admission: bool
    school: SchoolOut


class UserListOut(BaseModel):
    items: list[UserOut]
    limit: int
    offset: int
