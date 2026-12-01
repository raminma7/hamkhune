"""Background jobs on a Redis queue (SAQ). Request handlers call `enqueue(...)`; `python -m app.worker` runs them.
With HK_QUEUE=inline (tests) a job runs immediately in the calling task."""

import logging

from saq import Queue

from app.core.config import get_settings

log = logging.getLogger("hamkhuneh.jobs")
QUEUE_NAME = "hamkhuneh"
_queue: Queue | None = None


def get_queue() -> Queue:
    global _queue
    if _queue is None:
        _queue = Queue.from_url(get_settings().redis_url, name=QUEUE_NAME)
    return _queue


async def enqueue(function: str, *, key: str | None = None, retries: int = 3, job_timeout: int = 120, **kwargs) -> None:
    if get_settings().queue == "inline":
        from app.jobs.tasks import FUNCTIONS

        fn = {f.__name__: f for f in FUNCTIONS}[function]
        try:
            await fn({}, **kwargs)
        except Exception:  # inline mode must not break the request; the worker would retry
            log.exception("inline job %s failed", function)
        return
    await get_queue().enqueue(function, key=key, timeout=job_timeout, retries=retries, retry_delay=5.0, retry_backoff=True, **kwargs)
