from __future__ import annotations

import uuid

from app.main import app
from app.models.school import School
from app.modules.messaging.models import InboundMessage, OutboundMessage, WaContact, WebhookEvent
from app.modules.messaging.service import process_webhook_event
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.conftest import encode_payload, inbound_payload, sign_body, status_payload

client = TestClient(app)


def test_get_challenge_returns_hub_challenge() -> None:
    response = client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "local-verify-token",
            "hub.challenge": "challenge-token",
        },
    )
    assert response.status_code == 200
    assert response.text == "challenge-token"


def test_bad_signature_returns_401_and_writes_nothing(db: Session, school: School) -> None:
    before = db.scalar(select(func.count()).select_from(WebhookEvent))
    payload = inbound_payload(
        school.whatsapp_phone_number_id or "", "923001234567", "wamid.in.1", "hi"
    )
    raw = encode_payload(payload)
    response = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": "sha256=deadbeef", "Content-Type": "application/json"},
    )
    db.expire_all()
    after = db.scalar(select(func.count()).select_from(WebhookEvent))
    assert response.status_code == 401
    assert after == before


def test_duplicate_event_returns_200_without_second_insert(db: Session, school: School) -> None:
    payload = inbound_payload(
        school.whatsapp_phone_number_id or "", "923001234567", "wamid.in.dup", "hello"
    )
    raw = encode_payload(payload)
    headers = {"X-Hub-Signature-256": sign_body(raw), "Content-Type": "application/json"}
    first = client.post("/webhooks/whatsapp", content=raw, headers=headers)
    second = client.post("/webhooks/whatsapp", content=raw, headers=headers)
    db.expire_all()
    events = list(
        db.scalars(
            select(WebhookEvent).where(WebhookEvent.school_id == school.id)
        )
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert len(events) == 1
    assert events[0].processing_status == "pending"


def test_process_webhook_event_is_safe_to_rerun(db: Session, school: School) -> None:
    payload = inbound_payload(
        school.whatsapp_phone_number_id or "", "923009998887", "wamid.in.rerun", "Assalam"
    )
    raw = encode_payload(payload)
    response = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": sign_body(raw), "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    db.expire_all()
    event = db.scalar(select(WebhookEvent).where(WebhookEvent.school_id == school.id))
    assert event is not None
    process_webhook_event(event.id)
    process_webhook_event(event.id)
    db.expire_all()
    inbound = list(db.scalars(select(InboundMessage).where(InboundMessage.school_id == school.id)))
    contact = db.scalar(
        select(WaContact).where(WaContact.school_id == school.id, WaContact.wa_id == "923009998887")
    )
    stored = db.get(WebhookEvent, event.id)
    assert len(inbound) == 1
    assert contact is not None
    assert contact.whatsapp_opt_in_at is not None
    assert contact.opt_in_source == "inbound_message"
    assert stored is not None
    assert stored.processing_status == "processed"


def test_status_order_reversed_does_not_move_backward(db: Session, school: School) -> None:
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"test:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923001234567",
        wa_id="923001234567",
        mode="session",
        template_intent="notice",
        body="hello",
        status="read",
        attempt_count=1,
        provider_message_id="wamid.out.read",
    )
    db.add(outbound)
    db.commit()

    payload = status_payload(
        school.whatsapp_phone_number_id or "", "wamid.out.read", "sent", timestamp="1766160099"
    )
    raw = encode_payload(payload)
    response = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": sign_body(raw), "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    db.expire_all()
    event = db.scalar(
        select(WebhookEvent)
        .where(WebhookEvent.school_id == school.id)
        .order_by(WebhookEvent.created_at.desc())
    )
    assert event is not None
    process_webhook_event(event.id)
    db.expire_all()
    stored = db.get(OutboundMessage, outbound.id)
    assert stored is not None
    assert stored.status == "read"


def test_lost_response_healed_by_callback_data(db: Session, school: School) -> None:
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"lost:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923001234567",
        wa_id="923001234567",
        mode="session",
        template_intent="notice",
        body="hello",
        status="sending",
        attempt_count=0,
        provider_message_id=None,
    )
    db.add(outbound)
    db.commit()

    payload = status_payload(
        school.whatsapp_phone_number_id or "",
        "wamid.healed.1",
        "sent",
        callback_data=str(outbound.id),
    )
    raw = encode_payload(payload)
    response = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": sign_body(raw), "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    db.expire_all()
    event = db.scalar(select(WebhookEvent).where(WebhookEvent.school_id == school.id))
    assert event is not None
    process_webhook_event(event.id)
    db.expire_all()
    stored = db.get(OutboundMessage, outbound.id)
    assert stored is not None
    assert stored.provider_message_id == "wamid.healed.1"
    assert stored.status == "sent"
