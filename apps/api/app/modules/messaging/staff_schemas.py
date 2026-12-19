from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class TemplateCreateRequest(BaseModel):
    intent: str
    wa_template_name: str = Field(min_length=1)
    language: str = Field(min_length=1)
    school_id: uuid.UUID | None = None
    payload: dict | None = None


class TemplateOut(BaseModel):
    id: uuid.UUID
    school_id: uuid.UUID
    intent: str
    wa_template_name: str
    language: str
    status: str
    created_at: datetime
    updated_at: datetime


class TemplateListOut(BaseModel):
    items: list[TemplateOut]
    limit: int
    offset: int


class MessageOut(BaseModel):
    id: uuid.UUID
    school_id: uuid.UUID
    idempotency_key: str
    source_module: str
    source_id: uuid.UUID
    to_e164: str
    mode: str
    template_intent: str | None
    body: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class MessageListOut(BaseModel):
    items: list[MessageOut]
    limit: int
    offset: int
