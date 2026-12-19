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
from app.modules.messaging.models import MessageTemplate, OutboundMessage
from app.modules.messaging.policy import TEMPLATE_INTENTS
from app.modules.messaging.staff_schemas import (
    MessageListOut,
    MessageOut,
    TemplateCreateRequest,
    TemplateListOut,
    TemplateOut,
)


def _template_out(row: MessageTemplate) -> TemplateOut:
    return TemplateOut(
        id=row.id,
        school_id=row.school_id,
        intent=row.intent,
        wa_template_name=row.wa_template_name,
        language=row.language,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _message_out(row: OutboundMessage) -> MessageOut:
    return MessageOut(
        id=row.id,
        school_id=row.school_id,
        idempotency_key=row.idempotency_key,
        source_module=row.source_module,
        source_id=row.source_id,
        to_e164=row.to_e164,
        mode=row.mode,
        template_intent=row.template_intent,
        body=row.body,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_templates(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> TemplateListOut:
    require_admin(principal)
    rows = list(
        session.scalars(
            select(MessageTemplate)
            .where(MessageTemplate.school_id == principal.school_id)
            .order_by(MessageTemplate.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return TemplateListOut(
        items=[_template_out(row) for row in rows], limit=limit, offset=offset
    )


def get_template(session: Session, principal: Principal, template_id: uuid.UUID) -> TemplateOut:
    require_admin(principal)
    row = session.get(MessageTemplate, template_id)
    if row is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(row.school_id, principal)
    return _template_out(row)


def register_template(
    session: Session,
    principal: Principal,
    payload: TemplateCreateRequest,
    *,
    ip: str | None,
    request_id: str | None,
) -> TemplateOut:
    require_admin(principal)
    if payload.payload is not None:
        raise AppError("validation_error", "Raw WhatsApp payloads are not accepted")
    if payload.intent not in TEMPLATE_INTENTS:
        raise AppError("validation_error", "Unknown template intent")
    now = utcnow()
    row = MessageTemplate(
        id=uuid.uuid4(),
        school_id=principal.school_id,
        intent=payload.intent,
        wa_template_name=payload.wa_template_name,
        language=payload.language,
        status="approved",
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError("conflict", "Template is already registered") from exc
    insert_audit(
        session,
        school_id=principal.school_id,
        actor_user_id=principal.user_id,
        action="message_template.register",
        entity_type="message_template",
        entity_id=row.id,
        metadata={
            "intent": payload.intent,
            "wa_template_name": payload.wa_template_name,
            "language": payload.language,
            "fields": ["intent", "wa_template_name", "language"],
        },
        ip=ip,
        request_id=request_id,
    )
    session.commit()
    session.refresh(row)
    return _template_out(row)


def list_messages(
    session: Session,
    principal: Principal,
    *,
    limit: int,
    offset: int,
    source_module: str | None,
    source_id: uuid.UUID | None,
    status: str | None,
) -> MessageListOut:
    require_admin(principal)
    query = select(OutboundMessage).where(OutboundMessage.school_id == principal.school_id)
    if source_module:
        query = query.where(OutboundMessage.source_module == source_module)
    if source_id:
        query = query.where(OutboundMessage.source_id == source_id)
    if status:
        query = query.where(OutboundMessage.status == status)
    rows = list(
        session.scalars(
            query.order_by(OutboundMessage.created_at.desc()).limit(limit).offset(offset)
        )
    )
    return MessageListOut(items=[_message_out(row) for row in rows], limit=limit, offset=offset)


def get_message(session: Session, principal: Principal, message_id: uuid.UUID) -> MessageOut:
    require_admin(principal)
    row = session.get(OutboundMessage, message_id)
    if row is None:
        raise AppError("not_found", "Not found")
    not_found_if_other_school(row.school_id, principal)
    return _message_out(row)
