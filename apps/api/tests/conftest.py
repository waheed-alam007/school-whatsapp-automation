from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.school import School
from app.modules.auth.models import AuditLog, RefreshToken, User
from app.modules.messaging.models import (
    InboundMessage,
    MessageTemplate,
    OutboundMessage,
    WaContact,
    WebhookEvent,
)
from app.modules.messaging.providers.fake import get_fake_provider
from app.modules.students.models import (
    Enrollment,
    Guardian,
    Section,
    Student,
    Subject,
    TeacherAssignment,
)
from sqlalchemy import delete, select
from sqlalchemy.orm import Session


@pytest.fixture(autouse=True)
def _reset_fake_provider() -> Iterator[None]:
    provider = get_fake_provider()
    provider.reset()
    yield
    provider.reset()


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def school(db: Session) -> Iterator[School]:
    row = School(
        id=uuid.uuid4(),
        name="Test School",
        slug=f"test-{uuid.uuid4().hex[:10]}",
        timezone="Asia/Karachi",
        whatsapp_phone_number_id=f"pnid-{uuid.uuid4().hex[:12]}",
        whatsapp_business_account_id="waba-test",
        whatsapp_access_token="test-access-token",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        yield row
    finally:
        db.execute(delete(WebhookEvent).where(WebhookEvent.school_id == row.id))
        db.execute(delete(InboundMessage).where(InboundMessage.school_id == row.id))
        db.execute(delete(OutboundMessage).where(OutboundMessage.school_id == row.id))
        db.execute(delete(WaContact).where(WaContact.school_id == row.id))
        db.execute(delete(MessageTemplate).where(MessageTemplate.school_id == row.id))
        db.execute(delete(TeacherAssignment).where(TeacherAssignment.school_id == row.id))
        db.execute(delete(Enrollment).where(Enrollment.school_id == row.id))
        db.execute(delete(Guardian).where(Guardian.school_id == row.id))
        db.execute(delete(Student).where(Student.school_id == row.id))
        db.execute(delete(Section).where(Section.school_id == row.id))
        db.execute(delete(Subject).where(Subject.school_id == row.id))
        db.execute(delete(AuditLog).where(AuditLog.school_id == row.id))
        db.execute(delete(RefreshToken).where(RefreshToken.school_id == row.id))
        db.execute(delete(User).where(User.school_id == row.id))
        db.execute(delete(School).where(School.id == row.id))
        db.commit()


def sign_body(raw_body: bytes) -> str:
    secret = get_settings().whatsapp_app_secret.encode("utf-8")
    digest = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def inbound_payload(phone_number_id: str, wa_id: str, message_id: str, text: str) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-test",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550001111",
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [{"wa_id": wa_id, "profile": {"name": "Parent"}}],
                            "messages": [
                                {
                                    "from": wa_id,
                                    "id": message_id,
                                    "timestamp": "1766160000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def status_payload(
    phone_number_id: str,
    provider_message_id: str,
    status: str,
    callback_data: str | None = None,
    timestamp: str = "1766160001",
) -> dict:
    status_row: dict[str, str] = {
        "id": provider_message_id,
        "status": status,
        "timestamp": timestamp,
        "recipient_id": "923001234567",
    }
    if callback_data is not None:
        status_row["biz_opaque_callback_data"] = callback_data
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-test",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550001111",
                                "phone_number_id": phone_number_id,
                            },
                            "statuses": [status_row],
                        },
                    }
                ],
            }
        ],
    }


def encode_payload(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def count_webhook_events(session: Session) -> int:
    return len(list(session.scalars(select(WebhookEvent.id))))
