from __future__ import annotations

import logging
import uuid

from app.celery_app import celery_app
from app.modules.messaging.service import process_webhook_event as apply_webhook_event
from app.modules.messaging.service import send_outbound_message as deliver_outbound_message

logger = logging.getLogger("app.messaging.tasks")


@celery_app.task(name="process_webhook_event")
def process_webhook_event(event_id: str) -> None:
    logger.info(
        "process_webhook_event started",
        extra={"module_name": "messaging", "task": "process_webhook_event"},
    )
    apply_webhook_event(uuid.UUID(event_id))


@celery_app.task(name="send_outbound_message")
def send_outbound_message(outbound_id: str) -> None:
    logger.info(
        "send_outbound_message started",
        extra={
            "module_name": "messaging",
            "task": "send_outbound_message",
            "outbound_id": outbound_id,
        },
    )
    deliver_outbound_message(uuid.UUID(outbound_id))
