"""Celery application. Tasks stay thin: load inputs, call ai/ or engines/, persist results."""

from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)

celery_app = Celery(
    "specruby",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["worker.tasks", "app.modules.analysis.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    result_expires=3600,
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,  # a task lost when a worker dies is redelivered (tasks must be idempotent)
    task_reject_on_worker_lost=True,
    task_soft_time_limit=15 * 60,  # raises inside the task, which fails the job and refunds it
    task_time_limit=16 * 60,
    broker_transport_options={"max_retries": 1},  # fail fast so the API can report an unavailable queue
    task_publish_retry_policy={"max_retries": 1},
    worker_prefetch_multiplier=1,  # analysis tasks are long; don't hoard them
    task_default_queue="default",
    task_routes={"analysis.*": {"queue": "analysis"}, "documents.*": {"queue": "documents"}},
    broker_connection_retry_on_startup=True,
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=False,
)
