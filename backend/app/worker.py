"""Execution worker. Run one or more of these next to the API:  python -m app.worker

It polls the database for queued jobs and sends them to the runner service.
Run several processes to run several jobs at once.
"""

import logging
import signal
import time

from app.core.db import SessionLocal
from app.services.execution import recover_stale_jobs, run_worker_once
from app.services.ratelimit import purge_old
from app.services.runner_client import get_runner

log = logging.getLogger("codeorbit.worker")
IDLE_SLEEP_SECONDS = 1.0
RECOVER_EVERY_SECONDS = 30.0
PURGE_EVERY_SECONDS = 600  # old rate-limit counters

_stop = False


def _request_stop(*_: object) -> None:
    global _stop
    _stop = True  # finish the current job, then exit


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    runner = get_runner()  # fails fast if RUNNER_URL or RUNNER_SECRET is missing
    last_recover = 0.0
    last_purge = 0.0
    log.info("worker started")
    while not _stop:
        try:
            with SessionLocal() as db:
                if time.monotonic() - last_recover > RECOVER_EVERY_SECONDS:
                    recovered = recover_stale_jobs(db)
                    last_recover = time.monotonic()
                    if recovered:
                        log.warning("failed %d stale jobs", recovered)
                if time.monotonic() - last_purge > PURGE_EVERY_SECONDS:
                    purge_old(db)
                    last_purge = time.monotonic()
                handled = run_worker_once(db, runner)
        except Exception:  # keep the worker alive; the job stays 'running' until recovery fails it
            log.exception("worker error")
            handled = False
        if not handled:
            time.sleep(IDLE_SLEEP_SECONDS)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
