import logging

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger("app.worker")

settings = get_settings()
configure_logging(settings.log_level)

celery_app = Celery("schoolsystem", broker=settings.celery_broker_url)
celery_app.conf.update(
    task_ignore_result=True,
    result_backend=None,
    task_acks_late=True,
    worker_hijack_root_logger=False,
    beat_schedule={
        "m1-test-beat": {
            "task": "app.worker.ping",
            "schedule": crontab(minute="*"),
        }
    },
    timezone="UTC",
)


@celery_app.task(name="app.worker.ping")
def ping() -> str:
    logger.info("celery ping task executed", extra={"module_name": "worker"})
    return "pong"
