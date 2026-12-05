"""Flask Round Robin load balancer with background health checks."""

import os
import threading
import time
from typing import Dict, List, Optional
from urllib.parse import urlparse

import requests
from flask import Flask, Response, jsonify, request


HEALTH_INTERVAL = float(os.getenv("HEALTH_INTERVAL", "5"))
HEALTH_TIMEOUT = float(os.getenv("HEALTH_TIMEOUT", "1"))
PROXY_TIMEOUT = float(os.getenv("PROXY_TIMEOUT", "10"))
LB_PORT = int(os.getenv("LB_PORT", "8000"))


def parse_initial_instances() -> List[Dict]:
    urls = [item.strip() for item in os.getenv("INSTANCE_URLS", "").split(",") if item.strip()]
    result = []
    for url in urls:
        parsed = urlparse(url if "://" in url else f"http://{url}")
        if not parsed.hostname or not parsed.port:
            raise ValueError(f"INSTANCE_URLS entry must include host and port: {url}")
        result.append(
            {
                "host": parsed.hostname,
                "port": parsed.port,
                "available": False,
                "last_check": None,
                "last_error": None,
            }
        )
    return result


def target_url(target: Dict) -> str:
    return f"http://{target['host']}:{target['port']}"


def create_app(start_checker: bool = True) -> Flask:
    app = Flask(__name__)
    lock = threading.RLock()
    instances: List[Dict] = parse_initial_instances()
    round_robin_counter = 0
    stop_event = threading.Event()

    def check_one(target: Dict) -> bool:
        try:
            response = requests.get(f"{target_url(target)}/health", timeout=HEALTH_TIMEOUT)
            available = response.status_code == 200
            error = None if available else f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            available = False
            error = str(exc)
        with lock:
            target["available"] = available
            target["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            target["last_error"] = error
        return available

    def health_loop() -> None:
        while not stop_event.is_set():
            with lock:
                snapshot = list(instances)
            for target in snapshot:
                check_one(target)
            stop_event.wait(HEALTH_INTERVAL)

    if start_checker:
        checker = threading.Thread(target=health_loop, daemon=True, name="instance-health-checker")
        checker.start()
        app.extensions["health_checker"] = checker
    app.extensions["health_stop_event"] = stop_event

    @app.get("/health")
    def balancer_health():
        return jsonify(status="ok", component="load-balancer")

    @app.get("/instances")
    def list_instances():
        with lock:
            return jsonify(
                instances=[
                    {
                        "host": item["host"],
                        "port": item["port"],
                        "url": target_url(item),
                        "status": "available" if item["available"] else "unavailable",
                        "last_check": item["last_check"],
                        "last_error": item["last_error"],
                    }
                    for item in instances
                ]
            )

    @app.post("/instances")
    def add_instance():
        payload = request.get_json(silent=True) or {}
        host = str(payload.get("host", "")).strip()
        try:
            port = int(payload.get("port"))
        except (TypeError, ValueError):
            return jsonify(error="port must be an integer"), 400
        if not host or not (1 <= port <= 65535):
            return jsonify(error="host is required and port must be between 1 and 65535"), 400

        with lock:
            if any(item["host"] == host and item["port"] == port for item in instances):
                return jsonify(error="instance already exists", host=host, port=port), 409
            target = {
                "host": host,
                "port": port,
                "available": False,
                "last_check": None,
                "last_error": None,
            }
            instances.append(target)
        # Check immediately so the API response reflects the current state.
        check_one(target)
        with lock:
            status = "available" if target["available"] else "unavailable"
        return jsonify(host=host, port=port, status=status), 201

    @app.delete("/instances/<path:host_port>")
    def delete_instance(host_port: str):
        if ":" not in host_port:
            return jsonify(error="expected host:port"), 400
        host, port_text = host_port.rsplit(":", 1)
        try:
            port = int(port_text)
        except ValueError:
            return jsonify(error="port must be an integer"), 400
        with lock:
            original_count = len(instances)
            instances[:] = [
                item for item in instances
                if not (item["host"] == host and item["port"] == port)
            ]
            deleted = len(instances) != original_count
        if not deleted:
            return jsonify(error="instance not found", host=host, port=port), 404
        return jsonify(deleted=True, host=host, port=port), 200

    def choose_instance() -> Optional[Dict]:
        nonlocal round_robin_counter
        with lock:
            active = [item for item in instances if item["available"]]
            if not active:
                return None
            target = active[round_robin_counter % len(active)].copy()
            round_robin_counter += 1
            return target

    def proxy(path: str):
        target = choose_instance()
        if target is None:
            return jsonify(error="no available service instances"), 503

        url = f"{target_url(target)}/{path}" if path else f"{target_url(target)}/"
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower() not in {"host", "content-length", "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade"}
        }
        try:
            upstream = requests.request(
                method=request.method,
                url=url,
                params=request.args,
                data=request.get_data(),
                headers=headers,
                cookies=request.cookies,
                allow_redirects=False,
                timeout=PROXY_TIMEOUT,
            )
        except requests.RequestException as exc:
            # A request failure immediately marks the selected instance as unavailable.
            with lock:
                for item in instances:
                    if item["host"] == target["host"] and item["port"] == target["port"]:
                        item["available"] = False
                        item["last_error"] = str(exc)
                        break
            return jsonify(error="upstream request failed", instance=target_url(target)), 502

        excluded = {"content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"}
        response_headers = [
            (key, value) for key, value in upstream.headers.items()
            if key.lower() not in excluded
        ]
        return Response(upstream.content, status=upstream.status_code, headers=response_headers)

    @app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    @app.route("/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    def forward(path: str):
        return proxy(path)

    return app


if __name__ == "__main__":
    application = create_app(start_checker=True)
    application.run(host="0.0.0.0", port=LB_PORT, debug=False, use_reloader=False, threaded=True)
