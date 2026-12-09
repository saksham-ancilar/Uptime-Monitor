"""Celery application shared by the worker, the beat scheduler and the API.

Run with:
    celery -A app.celery_app worker   # executes tasks; scale horizontally
    celery -A app.celery_app beat     # schedules tasks; exactly one instance
"""

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_process_init

from app.config import get_settings

# How often beat looks for monitors that are due. Per-site intervals are
# stored in the database, so this only bounds how late a check can start.
DISPATCH_EVERY_SECONDS = 5.0

celery_app = Celery("uptime", broker=get_settings().redis_url, include=["app.tasks"])

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    # No task result is ever read, so no result backend is needed.
    task_ignore_result=True,
    # Acknowledge after the task ran, so a check is redelivered if a worker
    # dies midway, and take one message at a time so load spreads evenly.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    # Backstop for a check that hangs beyond httpx's own timeouts.
    task_soft_time_limit=120,
    task_time_limit=150,
    beat_schedule={
        "dispatch-due-checks": {
            "task": "app.tasks.dispatch_due_checks",
            "schedule": DISPATCH_EVERY_SECONDS,
            # A tick that was not picked up in time is superseded by the next.
            "options": {"expires": DISPATCH_EVERY_SECONDS},
        },
        "retry-pending-alerts": {
            "task": "app.tasks.retry_pending_alerts",
            "schedule": 60.0,
            "options": {"expires": 60.0},
        },
        "prune-old-checks": {
            "task": "app.tasks.prune_old_checks",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)


@worker_process_init.connect
def _reset_db_connections(**_kwargs) -> None:
    """Give each forked worker process its own database connections."""
    from app.db import engine

    engine.dispose(close=False)
