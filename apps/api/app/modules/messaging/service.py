from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import utcnow
from app.models.school import School
from app.modules.messaging.models import WebhookEvent
from app.modules.messaging.signatures import event_key_for_body, verify_signature

logger = logging.getLogger("app.messaging")


def extract_phone_number_id(payload: dict[str, Any]) -> str | None:
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            metadata = (change.get("value") or {}).get("metadata") or {}
            phone_number_id = metadata.get("phone_number_id")
            if phone_number_id:
                return str(phone_number_id)
    return None


def resolve_school_id(session: Session, phone_number_id: str | None) -> uuid.UUID | None:
    if not phone_number_id:
        return None
    school = session.scalar(
        select(School).where(School.whatsapp_phone_number_id == phone_number_id)
    )
    return school.id if school is not None else None


def accept_webhook(session: Session, raw_body: bytes, signature_header: str | None) -> str:
    """Verify, inbox, and return 'unauthorized' or 'accepted'. Writes nothing on bad signature."""
    settings = get_settings()
    if not verify_signature(raw_body, signature_header, settings.whatsapp_app_secret):
        logger.warning("webhook_signature_failed", extra={"module_name": "messaging"})
        return "unauthorized"

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    phone_number_id = extract_phone_number_id(payload)
    school_id = resolve_school_id(session, phone_number_id)
    event = WebhookEvent(
        id=uuid.uuid4(),
        school_id=school_id,
        provider_event_key=event_key_for_body(raw_body),
        payload=payload,
        processing_status="pending",
        created_at=utcnow(),
    )
    session.add(event)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        logger.info("webhook_duplicate", extra={"module_name": "messaging"})
        return "duplicate"

    _enqueue_process_webhook_event(event.id)
    return "accepted"


def _enqueue_process_webhook_event(event_id: uuid.UUID) -> None:
    from app.modules.messaging.tasks import process_webhook_event

    try:
        process_webhook_event.delay(str(event_id))
    except Exception:
        logger.exception(
            "failed to enqueue process_webhook_event",
            extra={"module_name": "messaging"},
        )
