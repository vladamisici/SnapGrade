"""Scan jobs go to Redis (RQ) when SNAPGRADE_REDIS_URL is set, otherwise run in-process."""
from fastapi import BackgroundTasks

from .config import get_settings
from .grading import process_batch


def enqueue_batch(batch_id: int, background: BackgroundTasks) -> str:
    settings = get_settings()
    if not settings.redis_url:
        background.add_task(process_batch, batch_id)
        return "inline"
    from redis import Redis
    from rq import Queue

    queue = Queue(settings.queue_name, connection=Redis.from_url(settings.redis_url))
    job = queue.enqueue("app.grading.process_batch", batch_id, job_timeout=3600, result_ttl=86400)
    return job.id
