"""The background worker: `python -m app.worker`. Sends email and runs the daily clean-up; run as many as you like."""

import asyncio
import logging

from saq import CronJob, Worker

from app.jobs import get_queue
from app.jobs.tasks import CRON, FUNCTIONS


def build_worker() -> Worker:
    by_name = {f.__name__: f for f in FUNCTIONS}
    cron = [CronJob(by_name[name], cron=expr, timeout=600) for name, expr in CRON]
    return Worker(get_queue(), functions=FUNCTIONS, cron_jobs=cron, concurrency=4)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    worker = build_worker()
    await worker.queue.connect()
    await worker.start()


if __name__ == "__main__":
    asyncio.run(main())
