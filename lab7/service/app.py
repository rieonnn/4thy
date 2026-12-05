"""Flask service instance used in the scaling laboratory."""

import os
import threading

from flask import Flask, jsonify

from .db import (
    increment_shared_visits,
    initialize_database,
    read_shared_visits,
)
from .jobs import start_scheduler


INSTANCE_ID = os.getenv("INSTANCE_ID", "instance-local")
PORT = int(os.getenv("PORT", "5001"))
COUNTER_BACKEND = os.getenv("COUNTER_BACKEND", "memory").lower()
ENABLE_JOBS = os.getenv("ENABLE_JOBS", "false").lower() in {"1", "true", "yes"}

_memory_lock = threading.Lock()
_memory_visits = 0


def create_app() -> Flask:
    global _memory_visits
    app = Flask(__name__)

    if COUNTER_BACKEND == "postgres":
        initialize_database()
        if ENABLE_JOBS:
            start_scheduler(INSTANCE_ID)
    elif COUNTER_BACKEND != "memory":
        raise ValueError("COUNTER_BACKEND must be either 'memory' or 'postgres'")

    @app.get("/health")
    def health():
        if COUNTER_BACKEND == "postgres":
            # Include database connectivity in the service health check.
            from .db import connect
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
        return jsonify(
            status="ok",
            instance_id=INSTANCE_ID,
            counter_backend=COUNTER_BACKEND,
        )

    @app.get("/process")
    def process():
        return jsonify(instance_id=INSTANCE_ID, message="request processed")

    @app.post("/visits")
    def increment_visits():
        global _memory_visits
        if COUNTER_BACKEND == "postgres":
            value = increment_shared_visits()
        else:
            with _memory_lock:
                _memory_visits += 1
                value = _memory_visits
        return jsonify(value=value, instance_id=INSTANCE_ID), 200

    @app.get("/visits")
    def get_visits():
        if COUNTER_BACKEND == "postgres":
            value = read_shared_visits()
        else:
            with _memory_lock:
                value = _memory_visits
        return jsonify(value=value, instance_id=INSTANCE_ID)

    return app


if __name__ == "__main__":
    application = create_app()
    # The development reloader is disabled so that the background scheduler
    # and health-check-related work are not started twice.
    application.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False, threaded=True)
