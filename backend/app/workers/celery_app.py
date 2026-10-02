from celery import Celery

from app.core.config import get_settings

celery_app = Celery("surag", broker=get_settings().celery_broker_url)
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_connect_timeout": 3},
    task_routes={"surag.dispatch_pending": {"queue": "cpu"}},
    beat_schedule={"dispatch-pending": {"task": "surag.dispatch_pending", "schedule": 15.0}},
)
celery_app.autodiscover_tasks(["app.workers"])
celery_app.conf.imports = ("app.workers.tasks", "app.workers.analysis_tasks", "app.workers.semantic_tasks", "app.workers.evaluation_tasks", "app.workers.export_tasks", "app.workers.highres_tasks", "app.workers.paired_change_tasks")
