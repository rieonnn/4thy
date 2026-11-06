"""Выбор версии сервиса через переменную APP_VARIANT."""
import os

variant = os.getenv("APP_VARIANT", "sync").lower()

if variant == "sync":
    from app.search_blocking import app
elif variant == "blocking":
    from app.search_blocking_async import app
elif variant == "async":
    from app.search_async import app
else:
    raise RuntimeError(
        "APP_VARIANT должен иметь значение sync, blocking или async"
    )
