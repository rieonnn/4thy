from datetime import date, datetime, timedelta
from decimal import Decimal

from app.flights import build_routes, generate_flights


def test_generator_is_deterministic_and_has_required_duration():
    day = date(2026, 11, 5)
    first = generate_flights(day, "OWN", 100)
    second = generate_flights(day, "OWN", 100)
    assert first == second
    assert len(first) == 100
    for flight in first:
        duration = flight["arrival"] - flight["departure"]
        assert timedelta(hours=1) <= duration <= timedelta(hours=6)
        assert flight["origin"] != flight["destination"]


def test_route_builder_returns_direct_route_and_sum_price():
    day = date(2026, 11, 5)
    flights = [
        {
            "carrier": "OWN",
            "flight_number": "OW0001",
            "origin": "A01",
            "destination": "A02",
            "departure": datetime(2026, 11, 5, 10, 0),
            "arrival": datetime(2026, 11, 5, 12, 0),
            "price": Decimal("100.00"),
        }
    ]
    routes = build_routes(flights, "A01", "A02", day)
    assert len(routes) == 1
    assert routes[0]["price"] == "100.00"
    assert routes[0]["transfers"] == 0


def test_route_builder_accepts_one_transfer_with_valid_connection():
    day = date(2026, 11, 5)
    flights = [
        {
            "carrier": "OWN", "flight_number": "OW0001", "origin": "A01",
            "destination": "A02", "departure": datetime(2026, 11, 5, 8, 0),
            "arrival": datetime(2026, 11, 5, 10, 0), "price": Decimal("100.00"),
        },
        {
            "carrier": "SUP1", "flight_number": "SU0001", "origin": "A02",
            "destination": "A03", "departure": datetime(2026, 11, 5, 12, 0),
            "arrival": datetime(2026, 11, 5, 14, 0), "price": Decimal("120.00"),
        },
    ]
    routes = build_routes(flights, "A01", "A03", day)
    assert len(routes) == 1
    assert routes[0]["transfers"] == 1
    assert routes[0]["price"] == "220.00"


def test_route_builder_rejects_invalid_connection_and_repeated_airport():
    day = date(2026, 11, 5)
    flights = [
        {
            "carrier": "OWN", "flight_number": "OW0001", "origin": "A01",
            "destination": "A02", "departure": datetime(2026, 11, 5, 8, 0),
            "arrival": datetime(2026, 11, 5, 10, 0), "price": Decimal("100.00"),
        },
        {
            "carrier": "SUP1", "flight_number": "SU0001", "origin": "A02",
            "destination": "A01", "departure": datetime(2026, 11, 5, 12, 0),
            "arrival": datetime(2026, 11, 5, 14, 0), "price": Decimal("120.00"),
        },
        {
            "carrier": "SUP2", "flight_number": "SU0002", "origin": "A02",
            "destination": "A03", "departure": datetime(2026, 11, 5, 10, 30),
            "arrival": datetime(2026, 11, 5, 12, 0), "price": Decimal("130.00"),
        },
    ]
    routes = build_routes(flights, "A01", "A03", day)
    assert routes == []


def test_route_builder_supports_two_transfers_and_uses_only_search_date():
    day = date(2026, 11, 5)
    flights = [
        {
            "carrier": "OWN", "flight_number": "OW0001", "origin": "A01",
            "destination": "A02", "departure": datetime(2026, 11, 5, 6, 0),
            "arrival": datetime(2026, 11, 5, 8, 0), "price": Decimal("100.00"),
        },
        {
            "carrier": "SUP1", "flight_number": "SU0001", "origin": "A02",
            "destination": "A03", "departure": datetime(2026, 11, 5, 9, 0),
            "arrival": datetime(2026, 11, 5, 11, 0), "price": Decimal("120.00"),
        },
        {
            "carrier": "SUP2", "flight_number": "SU0002", "origin": "A03",
            "destination": "A04", "departure": datetime(2026, 11, 5, 17, 0),
            "arrival": datetime(2026, 11, 5, 19, 0), "price": Decimal("130.00"),
        },
        {
            "carrier": "SUP3", "flight_number": "SU0003", "origin": "A01",
            "destination": "A04", "departure": datetime(2026, 11, 6, 9, 0),
            "arrival": datetime(2026, 11, 6, 11, 0), "price": Decimal("80.00"),
        },
    ]
    routes = build_routes(flights, "A01", "A04", day)
    assert len(routes) == 1
    assert routes[0]["transfers"] == 2
    assert routes[0]["price"] == "350.00"
    assert all(
        datetime.fromisoformat(segment["departure"]).date() == day
        for segment in routes[0]["segments"]
    )


def test_route_builder_rejects_connection_longer_than_six_hours():
    day = date(2026, 11, 5)
    flights = [
        {
            "carrier": "OWN", "flight_number": "OW0001", "origin": "A01",
            "destination": "A02", "departure": datetime(2026, 11, 5, 8, 0),
            "arrival": datetime(2026, 11, 5, 10, 0), "price": Decimal("100.00"),
        },
        {
            "carrier": "SUP1", "flight_number": "SU0001", "origin": "A02",
            "destination": "A03", "departure": datetime(2026, 11, 5, 16, 1),
            "arrival": datetime(2026, 11, 5, 18, 0), "price": Decimal("120.00"),
        },
    ]
    assert build_routes(flights, "A01", "A03", day) == []
