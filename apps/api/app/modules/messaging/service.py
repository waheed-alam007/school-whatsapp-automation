from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.events import event_bus
from app.core.time import utcnow
from app.models.school import School
from app.modules.messaging.events import InboundMessageReceived
from app.modules.messaging.models import (
    InboundMessage,
    MessageTemplate,
    OutboundMessage,
    WaContact,
    WebhookEvent,
)
from app.modules.messaging.phones import e164_from_wa_id, wa_id_from_e164
from app.modules.messaging.policy import decide_send_mode
from app.modules.messaging.providers import get_provider
from app.modules.messaging.providers.base import PermanentProviderError, TransientProviderError
from app.modules.messaging.schemas import EnqueueCommand, OutboundRef
from app.modules.messaging.signatures import event_key_for_body, verify_signature
from app.modules.messaging.status import TERMINAL_SEND_STATUSES, can_advance_status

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


def enqueue(session: Session, command: EnqueueCommand) -> OutboundRef:
    existing = _outbound_by_idempotency(session, command.school_id, command.idempotency_key)
    if existing is not None:
        return _to_ref(existing)

    wa_id = wa_id_from_e164(command.to_e164)
    contact = session.scalar(
        select(WaContact).where(WaContact.school_id == command.school_id, WaContact.wa_id == wa_id)
    )
    template = _approved_template(session, command.school_id, command.intent, command.language)
    decision = decide_send_mode(
        now=utcnow(),
        last_inbound_at=contact.last_inbound_at if contact is not None else None,
        has_approved_template=template is not None,
        opted_in=contact is not None and contact.whatsapp_opt_in_at is not None,
    )
    now = utcnow()
    row = OutboundMessage(
        id=uuid.uuid4(),
        school_id=command.school_id,
        idempotency_key=command.idempotency_key,
        source_module=command.source_module,
        source_id=command.source_id,
        to_e164=command.to_e164,
        wa_id=wa_id,
        mode=decision.mode,
        template_intent=command.intent,
        body=command.body,
        status=decision.status,
        attempt_count=0,
        last_error=decision.last_error,
        request_id=command.request_id,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _outbound_by_idempotency(session, command.school_id, command.idempotency_key)
        if existing is None:
            raise
        return _to_ref(existing)
    if row.status == "queued":
        _enqueue_send_outbound_message(row.id)
    return _to_ref(row)


def _outbound_by_idempotency(
    session: Session, school_id: uuid.UUID, idempotency_key: str
) -> OutboundMessage | None:
    return session.scalar(
        select(OutboundMessage).where(
            OutboundMessage.school_id == school_id,
            OutboundMessage.idempotency_key == idempotency_key,
        )
    )


def _approved_template(
    session: Session, school_id: uuid.UUID, intent: str, language: str
) -> MessageTemplate | None:
    return session.scalar(
        select(MessageTemplate).where(
            MessageTemplate.school_id == school_id,
            MessageTemplate.intent == intent,
            MessageTemplate.language == language,
            MessageTemplate.status == "approved",
        )
    )


def _to_ref(row: OutboundMessage) -> OutboundRef:
    return OutboundRef(
        id=row.id,
        school_id=row.school_id,
        status=row.status,
        idempotency_key=row.idempotency_key,
        mode=row.mode,
    )


MAX_SEND_ATTEMPTS = 8
RETRY_CAP_SECONDS = 30 * 60
SENDING_STALE_SECONDS = 5 * 60


def sweep_pending_webhook_events() -> int:
    session = SessionLocal()
    try:
        event_ids = list(
            session.scalars(
                select(WebhookEvent.id).where(WebhookEvent.processing_status == "pending")
            )
        )
    finally:
        session.close()
    for event_id in event_ids:
        _enqueue_process_webhook_event(event_id)
    return len(event_ids)


def sweep_outbound_retries() -> int:
    session = SessionLocal()
    now = utcnow()
    try:
        outbound_ids = list(
            session.scalars(
                select(OutboundMessage.id).where(
                    OutboundMessage.provider_message_id.is_(None),
                    OutboundMessage.status.in_(("queued", "retry_wait")),
                    (OutboundMessage.next_retry_at.is_(None))
                    | (OutboundMessage.next_retry_at <= now),
                )
            )
        )
    finally:
        session.close()
    for outbound_id in outbound_ids:
        _enqueue_send_outbound_message(outbound_id)
    return len(outbound_ids)


def send_outbound_message(outbound_id: uuid.UUID) -> None:
    session = SessionLocal()
    try:
        row = session.scalar(
            select(OutboundMessage).where(OutboundMessage.id == outbound_id).with_for_update()
        )
        if row is None:
            session.rollback()
            return
        if row.provider_message_id or row.status in TERMINAL_SEND_STATUSES:
            session.rollback()
            return
        if row.status == "sending" and row.locked_at is not None:
            age = (utcnow() - row.locked_at).total_seconds()
            if age < SENDING_STALE_SECONDS:
                session.rollback()
                return

        school = session.get(School, row.school_id)
        contact = session.scalar(
            select(WaContact).where(
                WaContact.school_id == row.school_id, WaContact.wa_id == row.wa_id
            )
        )
        template = None
        if row.template_intent:
            template = _approved_template(
                session, row.school_id, row.template_intent, "en"
            )
        decision = decide_send_mode(
            now=utcnow(),
            last_inbound_at=contact.last_inbound_at if contact is not None else None,
            has_approved_template=template is not None,
            opted_in=contact is not None and contact.whatsapp_opt_in_at is not None,
        )
        if decision.status == "failed":
            row.status = "failed"
            row.mode = decision.mode
            row.last_error = decision.last_error
            row.locked_at = None
            row.updated_at = utcnow()
            session.commit()
            logger.info(
                "outbound_failed",
                extra={
                    "module_name": "messaging",
                    "school_id": str(row.school_id),
                    "outbound_id": str(row.id),
                    "status": row.status,
                },
            )
            return

        row.mode = decision.mode
        row.status = "sending"
        row.locked_at = utcnow()
        row.updated_at = utcnow()
        session.commit()

        phone_number_id = school.whatsapp_phone_number_id if school is not None else None
        access_token = school.whatsapp_access_token if school is not None else None
        if not phone_number_id or not access_token:
            _mark_permanent_failure(outbound_id, "invalid_recipient")
            return

        provider = get_provider()
        try:
            if decision.mode == "session":
                result = provider.send_session(
                    phone_number_id=phone_number_id,
                    access_token=access_token,
                    to_wa_id=row.wa_id,
                    body=row.body or "",
                    callback_data=str(row.id),
                )
            else:
                result = provider.send_template(
                    phone_number_id=phone_number_id,
                    access_token=access_token,
                    to_wa_id=row.wa_id,
                    template_name=template.wa_template_name if template is not None else "",
                    language=template.language if template is not None else "en",
                    body=row.body,
                    callback_data=str(row.id),
                )
        except TransientProviderError as exc:
            _mark_transient_failure(outbound_id, str(exc) or "retrying")
            return
        except PermanentProviderError as exc:
            _mark_permanent_failure(outbound_id, str(exc) or "provider_rejected")
            return

        _mark_sent(outbound_id, result.provider_message_id)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _mark_sent(outbound_id: uuid.UUID, provider_message_id: str) -> None:
    session = SessionLocal()
    try:
        row = session.scalar(
            select(OutboundMessage).where(OutboundMessage.id == outbound_id).with_for_update()
        )
        if row is None:
            session.rollback()
            return
        if row.provider_message_id:
            session.rollback()
            return
        row.provider_message_id = provider_message_id
        if row.status in {"queued", "sending", "retry_wait"}:
            row.status = "sent"
        row.locked_at = None
        row.last_error = None
        row.updated_at = utcnow()
        session.commit()
        logger.info(
            "outbound_sent",
            extra={
                "module_name": "messaging",
                "school_id": str(row.school_id),
                "outbound_id": str(row.id),
                "attempt_count": row.attempt_count,
                "status": row.status,
            },
        )
    finally:
        session.close()


def _mark_transient_failure(outbound_id: uuid.UUID, error: str) -> None:
    session = SessionLocal()
    try:
        row = session.scalar(
            select(OutboundMessage).where(OutboundMessage.id == outbound_id).with_for_update()
        )
        if row is None or row.provider_message_id:
            session.rollback()
            return
        row.attempt_count += 1
        row.last_error = "retrying"
        row.locked_at = None
        row.updated_at = utcnow()
        if row.attempt_count >= MAX_SEND_ATTEMPTS:
            row.status = "failed"
            row.next_retry_at = None
            logger.info(
                "outbound_failed",
                extra={
                    "module_name": "messaging",
                    "school_id": str(row.school_id),
                    "outbound_id": str(row.id),
                    "attempt_count": row.attempt_count,
                    "status": row.status,
                },
            )
        else:
            delay = min(30 * (2 ** (row.attempt_count - 1)), RETRY_CAP_SECONDS)
            row.status = "retry_wait"
            row.next_retry_at = utcnow() + timedelta(seconds=delay)
            logger.info(
                "outbound_retry",
                extra={
                    "module_name": "messaging",
                    "school_id": str(row.school_id),
                    "outbound_id": str(row.id),
                    "attempt_count": row.attempt_count,
                    "status": row.status,
                },
            )
        del error
        session.commit()
    finally:
        session.close()


def _mark_permanent_failure(outbound_id: uuid.UUID, error: str) -> None:
    session = SessionLocal()
    try:
        row = session.scalar(
            select(OutboundMessage).where(OutboundMessage.id == outbound_id).with_for_update()
        )
        if row is None or row.provider_message_id:
            session.rollback()
            return
        row.status = "failed"
        row.last_error = error if error in {
            "outside_window",
            "template_missing",
            "opt_in_missing",
            "invalid_recipient",
            "provider_rejected",
        } else "provider_rejected"
        row.locked_at = None
        row.next_retry_at = None
        row.updated_at = utcnow()
        session.commit()
        logger.info(
            "outbound_failed",
            extra={
                "module_name": "messaging",
                "school_id": str(row.school_id),
                "outbound_id": str(row.id),
                "attempt_count": row.attempt_count,
                "status": row.status,
            },
        )
    finally:
        session.close()


def process_webhook_event(event_id: uuid.UUID) -> None:
    session = SessionLocal()
    try:
        event = session.scalar(
            select(WebhookEvent).where(WebhookEvent.id == event_id).with_for_update()
        )
        if event is None:
            session.rollback()
            return
        if event.processing_status in {"processed", "ignored"}:
            session.rollback()
            return
        if event.school_id is None:
            event.processing_status = "ignored"
            event.processed_at = utcnow()
            session.commit()
            return

        received_events = _apply_payload(session, event.school_id, event.payload or {})
        event.processing_status = "processed"
        event.processed_at = utcnow()
        session.commit()
        for received in received_events:
            event_bus.publish(received)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _apply_payload(
    session: Session, school_id: uuid.UUID, payload: dict[str, Any]
) -> list[InboundMessageReceived]:
    received_events: list[InboundMessageReceived] = []
    for value in _iter_change_values(payload):
        for message in value.get("messages") or []:
            received = _store_inbound_message(session, school_id, message)
            if received is not None:
                received_events.append(received)
        for status in value.get("statuses") or []:
            _apply_status(session, school_id, status)
    return received_events


def _iter_change_values(payload: dict[str, Any]) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            if isinstance(value, dict):
                values.append(value)
    return values


def _store_inbound_message(
    session: Session, school_id: uuid.UUID, message: dict[str, Any]
) -> InboundMessageReceived | None:
    provider_message_id = message.get("id")
    wa_id = message.get("from")
    if not provider_message_id or not wa_id:
        return None
    received_at = _parse_timestamp(message.get("timestamp"))
    body = None
    if message.get("type") == "text":
        body = (message.get("text") or {}).get("body")
    existing = session.scalar(
        select(InboundMessage).where(InboundMessage.provider_message_id == str(provider_message_id))
    )
    inbound_created = False
    if existing is None:
        inbound = InboundMessage(
            id=uuid.uuid4(),
            school_id=school_id,
            provider_message_id=str(provider_message_id),
            wa_id=str(wa_id),
            phone_e164=e164_from_wa_id(str(wa_id)),
            body=body,
            received_at=received_at,
            created_at=utcnow(),
        )
        session.add(inbound)
        session.flush()
        inbound_created = True
        inbound_id = inbound.id
        inbound_text = inbound.body
        inbound_received_at = inbound.received_at
    else:
        inbound_id = existing.id
        inbound_text = existing.body
        inbound_received_at = existing.received_at

    _upsert_contact(session, school_id, str(wa_id), received_at)
    if inbound_created:
        return InboundMessageReceived(
            school_id=school_id,
            inbound_message_id=inbound_id,
            wa_id=str(wa_id),
            text=inbound_text,
            received_at=inbound_received_at,
        )
    return None


def _upsert_contact(
    session: Session, school_id: uuid.UUID, wa_id: str, received_at: datetime
) -> None:
    contact = session.scalar(
        select(WaContact)
        .where(WaContact.school_id == school_id, WaContact.wa_id == wa_id)
        .with_for_update()
    )
    now = utcnow()
    if contact is None:
        contact = WaContact(
            id=uuid.uuid4(),
            school_id=school_id,
            wa_id=wa_id,
            phone_e164=e164_from_wa_id(wa_id),
            last_inbound_at=received_at,
            whatsapp_opt_in_at=received_at,
            opt_in_source="inbound_message",
            created_at=now,
            updated_at=now,
        )
        session.add(contact)
        session.flush()
        return
    if contact.last_inbound_at is None or received_at >= contact.last_inbound_at:
        contact.last_inbound_at = received_at
    if contact.whatsapp_opt_in_at is None:
        contact.whatsapp_opt_in_at = received_at
        contact.opt_in_source = "inbound_message"
    contact.updated_at = now


def _apply_status(session: Session, school_id: uuid.UUID, status_payload: dict[str, Any]) -> None:
    incoming = status_payload.get("status")
    provider_message_id = status_payload.get("id")
    callback_data = status_payload.get("biz_opaque_callback_data")
    if incoming not in {"sent", "delivered", "read", "failed"}:
        return

    outbound = None
    if provider_message_id:
        outbound = session.scalar(
            select(OutboundMessage)
            .where(
                OutboundMessage.school_id == school_id,
                OutboundMessage.provider_message_id == str(provider_message_id),
            )
            .with_for_update()
        )
    if outbound is None and callback_data:
        try:
            outbound_id = uuid.UUID(str(callback_data))
        except ValueError:
            outbound_id = None
        if outbound_id is not None:
            outbound = session.scalar(
                select(OutboundMessage)
                .where(
                    OutboundMessage.school_id == school_id,
                    OutboundMessage.id == outbound_id,
                )
                .with_for_update()
            )
            if (
                outbound is not None
                and outbound.provider_message_id is None
                and provider_message_id
            ):
                outbound.provider_message_id = str(provider_message_id)

    if outbound is None:
        return
    if (
        outbound.provider_message_id
        and provider_message_id
        and outbound.provider_message_id != str(provider_message_id)
    ):
        return
    if can_advance_status(outbound.status, str(incoming)):
        outbound.status = str(incoming)
        outbound.updated_at = utcnow()
        if incoming == "failed":
            outbound.last_error = "provider_rejected"


def _parse_timestamp(raw: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(raw), tz=UTC)
    except (TypeError, ValueError, OSError):
        return utcnow()


def _enqueue_send_outbound_message(outbound_id: uuid.UUID) -> None:
    from app.modules.messaging.tasks import send_outbound_message as send_task

    try:
        send_task.delay(str(outbound_id))
    except Exception:
        logger.exception(
            "failed to enqueue send_outbound_message",
            extra={"module_name": "messaging", "outbound_id": str(outbound_id)},
        )


def _enqueue_process_webhook_event(event_id: uuid.UUID) -> None:
    from app.modules.messaging.tasks import process_webhook_event as process_task

    try:
        process_task.delay(str(event_id))
    except Exception:
        logger.exception(
            "failed to enqueue process_webhook_event",
            extra={"module_name": "messaging"},
        )
