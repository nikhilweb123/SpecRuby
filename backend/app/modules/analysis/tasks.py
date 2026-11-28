import uuid

from app.db.session import get_sessionmaker
from app.modules.analysis.service import run_job
from worker.celery_app import celery_app


@celery_app.task(name="analysis.run_drawing_analysis", acks_late=True)
def run_drawing_analysis(job_id: str) -> str:
    """Idempotent: run_job ignores anything but a queued job, so redelivery is safe."""
    with get_sessionmaker()() as db:
        run_job(db, uuid.UUID(job_id))
    return job_id
