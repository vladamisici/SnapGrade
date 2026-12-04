"""OMR worker: python -m app.worker  (needs SNAPGRADE_REDIS_URL)."""
import logging

from redis import Redis
from rq import Queue, Worker

from .config import get_settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    if not settings.redis_url:
        raise SystemExit("SNAPGRADE_REDIS_URL is not set")
    # The API creates the tables; the worker only waits for jobs the API enqueued.
    connection = Redis.from_url(settings.redis_url)
    Worker([Queue(settings.queue_name, connection=connection)], connection=connection).work()


if __name__ == "__main__":
    main()
