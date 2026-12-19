from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.passwords import hash_password
from app.core.time import utcnow
from app.main import app
from app.models.school import School
from app.modules.auth.models import AuditLog, User
from app.modules.messaging.models import MessageTemplate, OutboundMessage
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

PASSWORD = "correct-horse-battery"


def _make_user(db: Session, school: School, role: str) -> User:
    now = datetime.now(UTC)
    user = User(
        id=uuid.uuid4(),
        school_id=school.id,
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.test",
        password_hash=hash_password(PASSWORD),
        full_name=f"{role.title()} User",
        role=role,
        is_active=True,
        alert_on_admission=False,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(client: TestClient, email: str) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200


def test_admin_can_list_and_register_templates(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    created = client.post(
        "/api/v1/message-templates",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
        json={"intent": "notice", "wa_template_name": "notice_v1", "language": "en"},
    )
    assert created.status_code == 200
    listed = client.get("/api/v1/message-templates")
    assert listed.status_code == 200
    assert any(item["wa_template_name"] == "notice_v1" for item in listed.json()["items"])
    db.expire_all()
    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.entity_id == uuid.UUID(created.json()["id"]),
            AuditLog.action == "message_template.register",
        )
    )
    assert audit is not None


def test_admin_can_list_messages_with_filters(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    source_id = uuid.uuid4()
    now = utcnow()
    row = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"notice:{source_id}:to:+923001234567",
        source_module="notices",
        source_id=source_id,
        to_e164="+923001234567",
        wa_id="923001234567",
        mode="template",
        template_intent="notice",
        body="Hello",
        status="queued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    client = TestClient(app)
    _login(client, admin.email)
    listed = client.get(
        "/api/v1/messages",
        params={"source_module": "notices", "source_id": str(source_id), "status": "queued"},
    )
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    empty = client.get("/api/v1/messages", params={"status": "sent"})
    assert empty.json()["items"] == []


def test_teacher_and_accountant_cannot_use_message_admin_apis(
    db: Session, school: School
) -> None:
    for role in ("teacher", "accountant"):
        user = _make_user(db, school, role)
        client = TestClient(app)
        _login(client, user.email)
        templates = client.get("/api/v1/message-templates")
        messages = client.get("/api/v1/messages")
        created = client.post(
            "/api/v1/message-templates",
            headers={"X-CSRF-Token": client.cookies["csrf_token"]},
            json={"intent": "notice", "wa_template_name": "notice_v1", "language": "en"},
        )
        assert templates.status_code == 403
        assert messages.status_code == 403
        assert created.status_code == 403


def test_foreign_template_and_message_are_not_found(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    other = School(
        id=uuid.uuid4(),
        name="Other",
        slug=f"other-{uuid.uuid4().hex[:10]}",
        timezone="Asia/Karachi",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(other)
    db.commit()
    now = utcnow()
    template = MessageTemplate(
        id=uuid.uuid4(),
        school_id=other.id,
        intent="notice",
        wa_template_name="notice_other",
        language="en",
        status="approved",
        created_at=now,
        updated_at=now,
    )
    message = OutboundMessage(
        id=uuid.uuid4(),
        school_id=other.id,
        idempotency_key=f"other-{uuid.uuid4().hex}",
        source_module="notices",
        source_id=uuid.uuid4(),
        to_e164="+923001234567",
        wa_id="923001234567",
        mode="session",
        body="Hi",
        status="queued",
        created_at=now,
        updated_at=now,
    )
    db.add(template)
    db.add(message)
    db.commit()
    client = TestClient(app)
    _login(client, admin.email)
    assert client.get(f"/api/v1/message-templates/{template.id}").status_code == 404
    assert client.get(f"/api/v1/messages/{message.id}").status_code == 404
    db.execute(delete(OutboundMessage).where(OutboundMessage.school_id == other.id))
    db.execute(delete(MessageTemplate).where(MessageTemplate.school_id == other.id))
    db.execute(delete(School).where(School.id == other.id))
    db.commit()


def test_staff_cannot_post_raw_whatsapp_payload(db: Session, school: School) -> None:
    admin = _make_user(db, school, "admin")
    client = TestClient(app)
    _login(client, admin.email)
    missing = client.post(
        "/api/v1/messages",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
        json={"to": "+923001234567", "text": "raw"},
    )
    assert missing.status_code in {404, 405}
    rejected = client.post(
        "/api/v1/message-templates",
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
        json={
            "intent": "notice",
            "wa_template_name": "notice_raw",
            "language": "ur",
            "payload": {"messaging_product": "whatsapp"},
        },
    )
    assert rejected.status_code == 422
