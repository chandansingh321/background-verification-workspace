"""Celery application configured with Redis broker and result backend."""

from celery import Celery

from agent.core.config import get_settings


def create_celery_app() -> Celery:
    """Instantiate and configure the Celery worker application."""
    settings = get_settings()
    app = Celery(
        "bgv_agent",
        broker=settings.effective_celery_broker_url,
        backend=settings.effective_celery_result_backend,
        include=["agent.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_always_eager=settings.celery_task_always_eager,
        task_store_eager_result=False,
    )
    return app


celery_app = create_celery_app()
