"""A 10-second periodic task coordinated by PostgreSQL advisory locks."""

import logging
import os
import threading
import time

import psycopg2

from .db import connect

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("periodic-job")


def run_job_for_slot(slot: int, instance_id: str) -> str:
    """Try to perform one job for a 10-second slot.

    The advisory transaction lock and the unique slot record are intentionally
    used together: the lock serializes contenders, while the primary key makes
    repeating a slot idempotent even if another instance checks after commit.
    """
    lock_key = int(os.getenv("JOB_LOCK_KEY", "7001"))
    work_seconds = max(0.0, float(os.getenv("JOB_WORK_SECONDS", "0.15")))

    try:
        with connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (lock_key,))
                lock_acquired = bool(cur.fetchone()[0])
                if not lock_acquired:
                    logger.info("slot=%s instance=%s: skipped, advisory lock is busy", slot, instance_id)
                    conn.rollback()
                    return "lock_busy"

                cur.execute("SELECT 1 FROM job_runs WHERE slot = %s", (slot,))
                already_done = cur.fetchone() is not None
                if already_done:
                    logger.info("slot=%s instance=%s: already completed by another instance", slot, instance_id)
                    conn.commit()
                    return "already_done"

                # This represents the useful work of the periodic task.
                # It remains inside the transaction while the advisory lock is held.
                if work_seconds:
                    time.sleep(work_seconds)

                cur.execute(
                    """
                    INSERT INTO job_runs (slot, instance_id, started_at)
                    VALUES (%s, %s, NOW())
                    ON CONFLICT (slot) DO NOTHING
                    """,
                    (slot, instance_id),
                )
                inserted = cur.rowcount == 1
            conn.commit()

        if inserted:
            logger.info("slot=%s instance=%s: task executed", slot, instance_id)
            return "executed"
        logger.info("slot=%s instance=%s: duplicate slot prevented", slot, instance_id)
        return "already_done"
    except psycopg2.Error:
        logger.exception("slot=%s instance=%s: periodic task failed", slot, instance_id)
        return "error"


def scheduler_loop(instance_id: str, interval_seconds: int = 10) -> None:
    """Run on aligned interval boundaries, not relative to process start time."""
    interval_seconds = max(1, int(interval_seconds))
    logger.info("scheduler started for instance=%s, interval=%ss", instance_id, interval_seconds)
    while True:
        now = time.time()
        next_boundary = (int(now) // interval_seconds + 1) * interval_seconds
        time.sleep(max(0.0, next_boundary - now))
        slot = (int(time.time()) // interval_seconds) * interval_seconds
        run_job_for_slot(slot, instance_id)


def start_scheduler(instance_id: str) -> threading.Thread:
    thread = threading.Thread(
        target=scheduler_loop,
        args=(instance_id, int(os.getenv("JOB_INTERVAL_SECONDS", "10"))),
        daemon=True,
        name=f"job-scheduler-{instance_id}",
    )
    thread.start()
    return thread
