"""Загрузка собственной базы на 120 дней, по 1500 рейсов в сутки."""
from datetime import date, timedelta

from sqlalchemy.dialects.postgresql import insert

from app.db import flights, make_sync_engine, metadata
from app.flights import generate_flights

DAYS_TO_SEED = 120
FLIGHTS_PER_DAY = 1500
CARRIER = "OWN"


def main() -> None:
    engine = make_sync_engine()
    metadata.create_all(engine)
    start_day = date.today()

    total = 0
    with engine.begin() as connection:
        for offset in range(DAYS_TO_SEED):
            current_day = start_day + timedelta(days=offset)
            rows = generate_flights(current_day, CARRIER, FLIGHTS_PER_DAY)
            statement = insert(flights).values(rows)
            statement = statement.on_conflict_do_nothing(
                constraint="uq_flight_identity"
            )
            result = connection.execute(statement)
            total += result.rowcount or 0

    engine.dispose()
    print(
        f"Загрузка завершена: {total} новых рейсов; "
        f"период {start_day} — {start_day + timedelta(days=DAYS_TO_SEED - 1)}"
    )


if __name__ == "__main__":
    main()
