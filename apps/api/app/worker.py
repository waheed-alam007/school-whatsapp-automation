import logging

from app.celery_app import celery_app
from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger("app.worker")

settings = get_settings()
configure_logging(settings.log_level)


@celery_app.task(name="app.worker.ping")
def ping() -> str:
    logger.info("celery ping task executed", extra={"module_name": "worker"})
    return "pong"
