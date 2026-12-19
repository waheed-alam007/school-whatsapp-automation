from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.context import get_principal, ignore_client_school_id
from app.core.db import get_session
from app.modules.messaging.staff_schemas import (
    MessageListOut,
    MessageOut,
    TemplateCreateRequest,
    TemplateListOut,
    TemplateOut,
)
from app.modules.messaging.staff_service import (
    get_message,
    get_template,
    list_messages,
    list_templates,
    register_template,
)

templates_router = APIRouter(prefix="/api/v1/message-templates", tags=["messaging"])
messages_router = APIRouter(prefix="/api/v1/messages", tags=["messaging"])


def _client_ip(request: Request) -> str | None:
    if request.client and request.client.host:
        return request.client.host
    return None


@templates_router.get("", response_model=TemplateListOut)
def list_templates_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    school_id: uuid.UUID | None = None,
) -> TemplateListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_templates(session, principal, limit=limit, offset=offset)


@templates_router.post("", response_model=TemplateOut)
def register_template_endpoint(
    payload: TemplateCreateRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> TemplateOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, payload.school_id)
    return register_template(
        session,
        principal,
        payload,
        ip=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )


@templates_router.get("/{template_id}", response_model=TemplateOut)
def get_template_endpoint(
    template_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> TemplateOut:
    principal = get_principal(request, session)
    return get_template(session, principal, template_id)


@messages_router.get("", response_model=MessageListOut)
def list_messages_endpoint(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    source_module: str | None = None,
    source_id: uuid.UUID | None = None,
    status: str | None = None,
    school_id: uuid.UUID | None = None,
) -> MessageListOut:
    principal = get_principal(request, session)
    ignore_client_school_id(principal, school_id)
    return list_messages(
        session,
        principal,
        limit=limit,
        offset=offset,
        source_module=source_module,
        source_id=source_id,
        status=status,
    )


@messages_router.get("/{message_id}", response_model=MessageOut)
def get_message_endpoint(
    message_id: uuid.UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> MessageOut:
    principal = get_principal(request, session)
    return get_message(session, principal, message_id)
