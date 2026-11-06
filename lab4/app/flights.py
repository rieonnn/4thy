"""Детерминированная генерация рейсов и чистая функция построения маршрутов."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import hashlib
import random
from typing import Iterable, Mapping, Any

AIRPORTS = tuple(
    f"A{i:02d}" for i in range(1, 31)
)


@dataclass(frozen=True)
class Flight:
    carrier: str
    flight_number: str
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    price: Decimal

    def as_dict(self) -> dict[str, Any]:
        return {
            "carrier": self.carrier,
            "flight_number": self.flight_number,
            "origin": self.origin,
            "destination": self.destination,
            "departure": self.departure,
            "arrival": self.arrival,
            "price": self.price,
        }


def generate_flights(day: date, carrier: str, count: int) -> list[dict[str, Any]]:
    """Генерирует одинаковый набор рейсов для одной пары carrier/day."""
    if count < 0:
        raise ValueError("Количество рейсов не может быть отрицательным")

    seed_text = f"{carrier}:{day.isoformat()}".encode("utf-8")
    seed = int.from_bytes(hashlib.sha256(seed_text).digest()[:8], "big")
    rng = random.Random(seed)

    result: list[dict[str, Any]] = []
    for index in range(count):
        origin_index = rng.randrange(len(AIRPORTS))
        destination_index = rng.randrange(len(AIRPORTS) - 1)
        if destination_index >= origin_index:
            destination_index += 1

        departure_minute = rng.randrange(0, 24 * 60)
        duration_minutes = rng.randint(60, 360)
        departure = datetime.combine(day, time.min) + timedelta(
            minutes=departure_minute
        )
        arrival = departure + timedelta(minutes=duration_minutes)
        price = Decimal(rng.randrange(2500, 35001)) / Decimal("100")

        flight = Flight(
            carrier=carrier,
            flight_number=f"{carrier[:2].upper()}{index + 1:04d}",
            origin=AIRPORTS[origin_index],
            destination=AIRPORTS[destination_index],
            departure=departure,
            arrival=arrival,
            price=price.quantize(Decimal("0.01")),
        )
        result.append(flight.as_dict())
    return result


def _value(item: Mapping[str, Any], key: str) -> Any:
    value = item[key]
    if key in {"departure", "arrival"} and isinstance(value, str):
        return datetime.fromisoformat(value)
    if key == "price" and not isinstance(value, Decimal):
        return Decimal(str(value))
    return value


def _normalise(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "carrier": str(_value(item, "carrier")),
        "flight_number": str(_value(item, "flight_number")),
        "origin": str(_value(item, "origin")),
        "destination": str(_value(item, "destination")),
        "departure": _value(item, "departure"),
        "arrival": _value(item, "arrival"),
        "price": _value(item, "price"),
    }


def build_routes(
    available_flights: Iterable[Mapping[str, Any]],
    origin: str,
    destination: str,
    flight_date: date,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Строит прямые маршруты и маршруты максимум с двумя пересадками.

    Функция не обращается к сети или базе данных. Все рейсы маршрута должны
    вылетать в flight_date; пересадка длится от 1 до 6 часов; аэропорты не
    должны повторяться.
    """
    flights = [
        _normalise(item)
        for item in available_flights
        if _value(item, "departure").date() == flight_date
    ]
    by_origin: dict[str, list[dict[str, Any]]] = {}
    for flight in flights:
        by_origin.setdefault(flight["origin"], []).append(flight)
    for group in by_origin.values():
        group.sort(key=lambda x: x["departure"])

    departure_index = {
        airport: [flight["departure"] for flight in group]
        for airport, group in by_origin.items()
    }
    min_connection = timedelta(hours=1)
    max_connection = timedelta(hours=6)
    routes: list[dict[str, Any]] = []

    def add_route(segments: list[dict[str, Any]]) -> None:
        total = sum((segment["price"] for segment in segments), Decimal("0.00"))
        routes.append(
            {
                "price": str(total.quantize(Decimal("0.01"))),
                "transfers": len(segments) - 1,
                "segments": [
                    {
                        **segment,
                        "departure": segment["departure"].isoformat(),
                        "arrival": segment["arrival"].isoformat(),
                        "price": str(segment["price"].quantize(Decimal("0.01"))),
                    }
                    for segment in segments
                ],
            }
        )

    for first in by_origin.get(origin, []):
        if first["destination"] == destination:
            add_route([first])
            continue

        visited_after_first = {origin, first["destination"]}
        second_group = by_origin.get(first["destination"], [])
        if not second_group:
            continue
        second_start = first["arrival"] + min_connection
        second_end = first["arrival"] + max_connection
        second_pos = bisect_left(departure_index[first["destination"]], second_start)

        for second in second_group[second_pos:]:
            if second["departure"] > second_end:
                break
            if second["destination"] in visited_after_first:
                continue
            if second["destination"] == destination:
                add_route([first, second])
                continue

            visited_after_second = visited_after_first | {second["destination"]}
            third_group = by_origin.get(second["destination"], [])
            if not third_group:
                continue
            third_start = second["arrival"] + min_connection
            third_end = second["arrival"] + max_connection
            third_pos = bisect_left(departure_index[second["destination"]], third_start)

            for third in third_group[third_pos:]:
                if third["departure"] > third_end:
                    break
                if third["destination"] in visited_after_second:
                    continue
                if third["destination"] == destination:
                    add_route([first, second, third])

    routes.sort(
        key=lambda route: (
            Decimal(route["price"]),
            route["transfers"],
            tuple(segment["flight_number"] for segment in route["segments"]),
        )
    )
    return routes[:limit]
