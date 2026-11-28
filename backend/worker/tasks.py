from worker.celery_app import celery_app


@celery_app.task(name="worker.tasks.ping")
def ping() -> str:
    """Round-trip check used to verify broker → worker → result backend."""
    return "pong"
