"""PostgreSQL helpers used by the service instances."""

import os
import time
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor


def database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is required when COUNTER_BACKEND=postgres")
    return value


@contextmanager
def connect():
    conn = psycopg2.connect(database_url(), connect_timeout=3)
    try:
        yield conn
    finally:
        conn.close()


def initialize_database(retries: int = 20, delay: float = 2.0) -> None:
    """Create the required tables and the initial shared counter row."""
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS counters (
                            name  TEXT PRIMARY KEY,
                            value BIGINT NOT NULL DEFAULT 0
                        )
                        """
                    )
                    cur.execute(
                        """
                        INSERT INTO counters (name, value)
                        VALUES ('visits', 0)
                        ON CONFLICT (name) DO NOTHING
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS job_runs (
                            slot BIGINT PRIMARY KEY,
                            instance_id TEXT NOT NULL,
                            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        )
                        """
                    )
                conn.commit()
            print("[database] schema is ready", flush=True)
            return
        except psycopg2.Error as exc:
            last_error = exc
            print(
                f"[database] connection attempt {attempt}/{retries} failed: {exc}",
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError(f"PostgreSQL did not become available: {last_error}")


def increment_shared_visits() -> int:
    """Atomically increment the shared counter in one SQL UPDATE."""
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value"
            )
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("The 'visits' row is missing from counters")
            value = int(row[0])
        conn.commit()
    return value


def read_shared_visits() -> int:
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM counters WHERE name = 'visits'")
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("The 'visits' row is missing from counters")
            return int(row[0])


def reset_shared_visits() -> None:
    """Convenience helper for reproducing the Section IV experiment."""
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE counters SET value = 0 WHERE name = 'visits'")
        conn.commit()


def get_job_runs():
    with connect() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT slot, instance_id, started_at FROM job_runs ORDER BY slot"
            )
            return cur.fetchall()
