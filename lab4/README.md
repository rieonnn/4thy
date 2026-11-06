# Лабораторная работа №4. Асинхронная модель исполнения компонента

Проект реализует агрегатор поиска авиаперелётов по требованиям методического руководства.

## Состав проекта

- `app/db.py` — таблица PostgreSQL, индекс по времени вылета и выборка рейсов за день.
- `app/flights.py` — детерминированная генерация рейсов и чистая функция построения маршрутов.
- `app/seed.py` — загрузка 120 дней по 1500 рейсов в собственную базу.
- `supplier/main.py` — заглушка внешнего поставщика с задержками, ошибками 500 и `/health`.
- `app/search_blocking.py` — задача 3.3, синхронный вариант.
- `app/search_blocking_async.py` — задача 4.1, `async def` с блокирующими вызовами.
- `app/search_async.py` — задача 4.2, неблокирующий вариант с `httpx`, `asyncpg`, `gather`, `timeout` и `lifespan`.
- `load_test.py` — нагрузочный скрипт для закрытого и открытого режимов и мониторинга `/health`.
- `docker-compose.yml` — PostgreSQL, три поставщика и сервис поиска.

## Запуск

Требуется Docker Desktop с Docker Compose. Для запуска нагрузочного клиента на компьютере установите `httpx`: `pip install -r requirements-load.txt`.

```bash
docker compose up -d --build
docker compose ps
```

После готовности контейнеров загрузить данные собственной базы:

```bash
docker compose exec search python -m app.seed
```

Для синхронной версии в `docker-compose.yml` используется `APP_VARIANT: "sync"`.
Для задачи 4.1 изменить значение на `blocking`, для задачи 4.2 — на `async`.
После изменения варианта пересобрать и перезапустить сервис:

```bash
docker compose up -d --build search
```

## Замеры задачи 3.6

Команды запускать с компьютера, где доступен Python и установлены зависимости из `requirements.txt`.

```bash
python load_test.py --mode closed --clients 1 --duration 60 --warmup 10 --timeout 30
python load_test.py --mode closed --clients 10 --duration 60 --warmup 10 --timeout 30
python load_test.py --mode closed --clients 40 --duration 60 --warmup 10 --timeout 30
python load_test.py --mode closed --clients 80 --duration 60 --warmup 10 --timeout 30
python load_test.py --mode open --rate 5 --duration 60 --warmup 10 --timeout 30
```

Скрипт выводит показатели поиска и `/health`: число запросов, запросы в секунду, p50, p95, p99, максимум, число и долю ошибок. Перцентили рассчитаны методом ближайшего ранга.

## Профилирование задачи 3.6 при C=10

Во время выполнения соответствующего нагрузочного теста в другом терминале выполнить:

```bash
docker compose exec -u root search py-spy record --pid 1 --duration 60 -o /results/profile_active.svg
docker compose exec -u root search py-spy record --pid 1 --duration 60 --idle -o /results/profile_idle.svg
```

Профилирование выполняется при нагрузке C=10; нагрузочный скрипт запускается одновременно во втором терминале. Оба файла сохраняются в контейнере в каталоге `/results`. Затем скопируйте файлы на хост:

```bash
mkdir -p results
docker compose cp search:/results/profile_active.svg ./results/profile_active.svg
docker compose cp search:/results/profile_idle.svg ./results/profile_idle.svg
```

Для задачи 4.1 под нагрузкой снять стек основного процесса:

```bash
docker compose exec -u root search py-spy dump --pid 1
```

## Переключение версий

После каждого изменения `APP_VARIANT` пересобрать только сервис поиска. Значения:

- `sync` — синхронные `def`, `requests`, синхронный SQLAlchemy;
- `blocking` — обработчики `async def`, но внутри остаются блокирующие вызовы версии `sync`;
- `async` — асинхронные `httpx.AsyncClient`, SQLAlchemy с `asyncpg` и конкурентный опрос источников.

## Локальные проверки

```bash
pip install -r requirements.txt
pytest -q
```

Тесты проверяют детерминированность генератора, диапазон длительности рейсов, прямые маршруты, пересадку и запрет циклического маршрута. Они не заменяют нагрузочные замеры Docker/PostgreSQL.
