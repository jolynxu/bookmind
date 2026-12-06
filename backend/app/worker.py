"""Celery worker: a separate process that pulls jobs off a Redis queue.

The API puts a message on the queue ("process book 7") and returns right
away. This worker picks the message up and does the slow work. You can run
several workers to process several books in parallel.

Run with:  celery -A app.worker worker --loglevel=info
"""
from celery import Celery

from app.config import get_settings
from app.db import SessionLocal

settings = get_settings()

celery_app = Celery("bookmind", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_acks_late=True,  # only remove a job from the queue once it finished
    worker_prefetch_multiplier=1,  # long jobs: take one at a time
)


@celery_app.task(name="process_book")
def process_book_task(book_id: int) -> None:
    from app.services.processing import process_book

    with SessionLocal() as db:
        process_book(db, book_id)
