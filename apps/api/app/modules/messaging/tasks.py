from __future__ import annotations

import logging
import uuid

from app.celery_app import celery_app
from app.modules.messaging.service import process_webhook_event as apply_webhook_event

logger = logging.getLogger("app.messaging.tasks")


@celery_app.task(name="process_webhook_event")
def process_webhook_event(event_id: str) -> None:
    logger.info(
        "process_webhook_event started",
        extra={"module_name": "messaging", "task": "process_webhook_event"},
    )
    apply_webhook_event(uuid.UUID(event_id))
