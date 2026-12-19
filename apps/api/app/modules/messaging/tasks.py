from __future__ import annotations

import logging

from app.celery_app import celery_app

logger = logging.getLogger("app.messaging.tasks")


@celery_app.task(name="process_webhook_event")
def process_webhook_event(event_id: str) -> None:
    logger.info(
        "process_webhook_event queued",
        extra={"module_name": "messaging", "task": "process_webhook_event"},
    )
    del event_id
