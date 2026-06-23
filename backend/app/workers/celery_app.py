from celery import Celery
from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "benchmind",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks", "app.workers.webhook"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,   # fair distribution across workers
    task_soft_time_limit=3600,      # 1h soft limit
    task_time_limit=7200,           # 2h hard limit
    result_expires=86400,           # 24h result TTL
)
