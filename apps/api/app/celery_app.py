from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("schoolsystem", broker=settings.celery_broker_url)
celery_app.conf.update(
    task_ignore_result=True,
    result_backend=None,
    task_acks_late=True,
    worker_hijack_root_logger=False,
    beat_schedule={
        "pending-webhook-sweep": {
            "task": "sweep_pending_webhook_events",
            "schedule": crontab(minute="*"),
        },
        "outbound-retry-sweep": {
            "task": "sweep_outbound_retries",
            "schedule": crontab(minute="*"),
        },
    },
    timezone="UTC",
    imports=("app.worker", "app.modules.messaging.tasks"),
)
