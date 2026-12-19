from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.db import get_session
from app.modules.auth.models import AuditLog
from app.modules.auth.permissions import require_admin

router = APIRouter(prefix="/api/v1/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    id: int
    school_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    metadata: dict[str, Any]
    request_id: str | None
    created_at: datetime


class AuditLogListOut(BaseModel):
    items: list[AuditLogOut]
    limit: int
    offset: int


@router.get("", response_model=AuditLogListOut)
def list_audit_logs(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> AuditLogListOut:
    principal = get_principal(request, session)
    require_admin(principal)
    ignore_client_school_id(principal, school_id)
    rows = list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.school_id == principal.school_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return AuditLogListOut(
        items=[
            AuditLogOut(
                id=row.id,
                school_id=row.school_id,
                actor_user_id=row.actor_user_id,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                metadata=row.metadata_,
                request_id=row.request_id,
                created_at=row.created_at,
            )
            for row in rows
        ],
        limit=limit,
        offset=offset,
    )
