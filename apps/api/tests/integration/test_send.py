from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

from app.models.school import School
from app.modules.messaging.models import MessageTemplate, OutboundMessage, WaContact
from app.modules.messaging.providers.fake import get_fake_provider
from app.modules.messaging.schemas import EnqueueCommand
from app.modules.messaging.service import enqueue, send_outbound_message
from sqlalchemy.orm import Session


def _contact(db: Session, school: School, wa_id: str, inbound_at: datetime | None) -> WaContact:
    row = WaContact(
        id=uuid.uuid4(),
        school_id=school.id,
        wa_id=wa_id,
        phone_e164=f"+{wa_id}",
        last_inbound_at=inbound_at,
        whatsapp_opt_in_at=inbound_at,
        opt_in_source="inbound_message" if inbound_at else None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    return row


def test_enqueue_returns_existing_row_on_idempotency_conflict(db: Session, school: School) -> None:
    _contact(db, school, "923001111111", datetime.now(UTC))
    command = EnqueueCommand(
        school_id=school.id,
        idempotency_key="notice:1:to:+923001111111",
        source_module="notices",
        source_id=uuid.uuid4(),
        to_e164="+923001111111",
        intent="notice",
        body="Picnic on Friday",
    )
    first = enqueue(db, command)
    second = enqueue(db, command)
    assert first.id == second.id


def test_missing_template_outside_window_creates_failed_row(db: Session, school: School) -> None:
    command = EnqueueCommand(
        school_id=school.id,
        idempotency_key=f"notice:missing:{uuid.uuid4()}",
        source_module="notices",
        source_id=uuid.uuid4(),
        to_e164="+923002222222",
        intent="notice",
        body="Hello",
    )
    ref = enqueue(db, command)
    row = db.get(OutboundMessage, ref.id)
    assert row is not None
    assert row.status == "failed"
    assert row.last_error in {"template_missing", "opt_in_missing"}


def test_two_workers_racing_produce_one_provider_call(db: Session, school: School) -> None:
    _contact(db, school, "923003333333", datetime.now(UTC))
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"race:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923003333333",
        wa_id="923003333333",
        mode="session",
        template_intent="notice",
        body="Race body",
        status="queued",
        attempt_count=0,
    )
    db.add(outbound)
    db.commit()
    outbound_id = outbound.id

    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait()
            send_outbound_message(outbound_id)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    provider = get_fake_provider()
    db.expire_all()
    stored = db.get(OutboundMessage, outbound_id)
    assert stored is not None
    assert stored.provider_message_id is not None
    assert stored.status == "sent"
    assert len(provider.calls) == 1
    assert provider.calls[0].callback_data == str(outbound_id)


def test_send_re_run_does_not_call_provider_again(db: Session, school: School) -> None:
    _contact(db, school, "923004444444", datetime.now(UTC))
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"rerun:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923004444444",
        wa_id="923004444444",
        mode="session",
        template_intent="notice",
        body="Once",
        status="queued",
        attempt_count=0,
    )
    db.add(outbound)
    db.commit()
    send_outbound_message(outbound.id)
    send_outbound_message(outbound.id)
    assert len(get_fake_provider().calls) == 1


def test_lost_response_row_with_provider_id_is_not_resent(db: Session, school: School) -> None:
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"healed:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923005555555",
        wa_id="923005555555",
        mode="session",
        template_intent="notice",
        body="Healed",
        status="sent",
        attempt_count=1,
        provider_message_id="wamid.already",
    )
    db.add(outbound)
    db.commit()
    send_outbound_message(outbound.id)
    assert get_fake_provider().calls == []


def test_template_send_outside_window(db: Session, school: School) -> None:
    _contact(db, school, "923006666666", datetime.now(UTC) - timedelta(hours=30))
    db.add(
        MessageTemplate(
            id=uuid.uuid4(),
            school_id=school.id,
            intent="notice",
            wa_template_name="notice_v1",
            language="en",
            status="approved",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
    )
    db.commit()
    outbound = OutboundMessage(
        id=uuid.uuid4(),
        school_id=school.id,
        idempotency_key=f"template:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+923006666666",
        wa_id="923006666666",
        mode="template",
        template_intent="notice",
        body="Template body",
        status="queued",
        attempt_count=0,
    )
    db.add(outbound)
    db.commit()
    send_outbound_message(outbound.id)
    calls = get_fake_provider().calls
    assert len(calls) == 1
    assert calls[0].kind == "template"
    assert calls[0].template_name == "notice_v1"
