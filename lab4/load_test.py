"""Нагрузочный скрипт: замкнутый и открытый режимы, плюс мониторинг /health."""
from __future__ import annotations

import argparse
import asyncio
from datetime import date, timedelta
import math
import random
import statistics
import time
from typing import Any

import httpx

AIRPORTS = [f"A{i:02d}" for i in range(1, 31)]


def percentile_nearest_rank(values: list[float], percentile: float) -> float:
    """Перцентиль методом ближайшего ранга: ceil(p/100 * n)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile / 100 * len(ordered)) - 1)
    return ordered[index]


def summarize(samples: list[dict[str, Any]], elapsed: float) -> dict[str, Any]:
    durations = [item["duration_ms"] for item in samples]
    errors = sum(item["error"] for item in samples)
    return {
        "requests": len(samples),
        "requests_per_second": round(len(samples) / elapsed, 3) if elapsed else 0,
        "p50_ms": round(percentile_nearest_rank(durations, 50), 3),
        "p95_ms": round(percentile_nearest_rank(durations, 95), 3),
        "p99_ms": round(percentile_nearest_rank(durations, 99), 3),
        "max_ms": round(max(durations), 3) if durations else 0,
        "errors": errors,
        "error_percent": round(errors / len(samples) * 100, 3) if samples else 0,
    }


def pick_query(rng: random.Random, start_day: date) -> dict[str, str]:
    origin = rng.choice(AIRPORTS)
    destination = rng.choice([code for code in AIRPORTS if code != origin])
    selected_day = start_day + timedelta(days=rng.randrange(0, 120))
    return {
        "origin": origin,
        "destination": destination,
        "date": selected_day.isoformat(),
    }


async def make_request(
    client: httpx.AsyncClient,
    base_url: str,
    params: dict[str, str],
    target: list[dict[str, Any]],
    capture_from: float,
    capture_until: float,
) -> None:
    started = time.perf_counter()
    error = False
    try:
        response = await client.get(f"{base_url}/search", params=params)
        if response.status_code >= 400:
            error = True
    except (httpx.HTTPError, asyncio.TimeoutError):
        error = True
    ended = time.perf_counter()
    if capture_from <= started <= capture_until:
        target.append(
            {
                "duration_ms": (ended - started) * 1000,
                "error": error,
            }
        )


async def monitor_health(
    client: httpx.AsyncClient,
    base_url: str,
    samples: list[dict[str, Any]],
    capture_from: float,
    capture_until: float,
    stop_event: asyncio.Event,
) -> None:
    next_poll = time.perf_counter()
    while not stop_event.is_set():
        started = time.perf_counter()
        error = False
        try:
            response = await client.get(f"{base_url}/health")
            if response.status_code >= 400:
                error = True
        except (httpx.HTTPError, asyncio.TimeoutError):
            error = True
        ended = time.perf_counter()
        if capture_from <= started <= capture_until:
            samples.append(
                {
                    "duration_ms": (ended - started) * 1000,
                    "error": error,
                }
            )
        next_poll += 0.1
        # Соблюдаем 100-мс расписание; если ответ задержался, следующий
        # запрос отправляется сразу после завершения предыдущего.
        await asyncio.sleep(max(0.0, next_poll - time.perf_counter()))


async def run_closed(
    client: httpx.AsyncClient,
    base_url: str,
    clients_count: int,
    total_time: float,
    capture_from: float,
    capture_until: float,
    target: list[dict[str, Any]],
    query_rng: random.Random,
) -> None:
    stop_at = time.perf_counter() + total_time

    async def worker(worker_id: int) -> None:
        while time.perf_counter() < stop_at:
            params = pick_query(query_rng, date.today())
            await make_request(
                client, base_url, params, target, capture_from, capture_until
            )

    await asyncio.gather(*(worker(i) for i in range(clients_count)))


async def run_open(
    client: httpx.AsyncClient,
    base_url: str,
    rate: float,
    total_time: float,
    capture_from: float,
    capture_until: float,
    target: list[dict[str, Any]],
    query_rng: random.Random,
    interval_rng: random.Random,
) -> None:
    stop_at = time.perf_counter() + total_time
    tasks: set[asyncio.Task] = set()

    while time.perf_counter() < stop_at:
        params = pick_query(query_rng, date.today())
        task = asyncio.create_task(
            make_request(client, base_url, params, target, capture_from, capture_until)
        )
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        await asyncio.sleep(interval_rng.expovariate(rate))

    if tasks:
        await asyncio.gather(*list(tasks), return_exceptions=True)


async def main_async(args: argparse.Namespace) -> None:
    base_url = args.base_url.rstrip("/")
    total_time = args.warmup + args.duration
    loop_start = time.perf_counter()
    capture_from = loop_start + args.warmup
    capture_until = capture_from + args.duration

    search_samples: list[dict[str, Any]] = []
    health_samples: list[dict[str, Any]] = []
    stop_health = asyncio.Event()
    query_rng = random.Random(42)
    interval_rng = random.Random(420)

    timeout = httpx.Timeout(args.timeout)
    limits = httpx.Limits(max_connections=1000, max_keepalive_connections=100)
    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        health_task = asyncio.create_task(
            monitor_health(
                client,
                base_url,
                health_samples,
                capture_from,
                capture_until,
                stop_health,
            )
        )

        if args.mode == "closed":
            await run_closed(
                client,
                base_url,
                args.clients,
                total_time,
                capture_from,
                capture_until,
                search_samples,
                query_rng,
            )
        else:
            await run_open(
                client,
                base_url,
                args.rate,
                total_time,
                capture_from,
                capture_until,
                search_samples,
                query_rng,
                interval_rng,
            )

        stop_health.set()
        await health_task

    search_result = summarize(search_samples, args.duration)
    health_result = summarize(health_samples, args.duration)
    print("SEARCH", search_result)
    print("HEALTH", health_result)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--mode", choices=["closed", "open"], required=True)
    parser.add_argument("--clients", type=int, default=1)
    parser.add_argument("--rate", type=float, default=5.0)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    if arguments.clients < 1 or arguments.rate <= 0:
        raise SystemExit("clients должен быть >= 1, rate должен быть > 0")
    asyncio.run(main_async(arguments))
