# Лабораторная работа № 6 — GraphQL-интерфейс

Полный проект учебного сервиса доставки еды из ресторанов по методическому руководству ЛР № 6.

## Состав проекта

- `app/db.py` — модели SQLAlchemy, подключение к PostgreSQL и функции чтения данных;
- `app/services.py` — создание заказа, проверки предметной области и переходы состояний;
- `app/events.py` — внутрипроцессные очереди событий для подписок;
- `app/schema.py` — типы Strawberry, `Query`, `Mutation`, DataLoader и `Subscription`;
- `app/main.py` — приложение FastAPI и маршрут `/graphql`;
- `app/seed.py` — заполнение базы начальными данными;
- `Dockerfile`, `docker-compose.yml` — запуск приложения и PostgreSQL;
- `queries/` — готовые запросы GraphQL для проверки.

## Запуск через Docker Compose

1. Установить Docker Desktop и запустить Docker Engine.
2. При необходимости скопировать `.env.example` в `.env` и изменить параметры подключения. Значения по умолчанию предназначены для локальной учебной среды.
3. Из корневой папки проекта выполнить:

   ```bash
   docker compose up --build
   ```

4. В другом терминале, находясь в корневой папке проекта, заполнить базу:

   ```bash
   docker compose run --rm api python -m app.seed
   ```

5. Открыть GraphiQL:

   `http://localhost:8000/graphql`

6. Проверить состояние приложения:

   `http://localhost:8000/health`

Остановка контейнеров: `Ctrl+C`, затем `docker compose down`.

Для полного удаления базы вместе с сохранёнными данными используется `docker compose down -v`. Команда удаляет том PostgreSQL.

## Локальный запуск без Docker

Требуются Python 3.12 и доступный сервер PostgreSQL.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
$env:DATABASE_URL="postgresql+asyncpg://lr6:lr6pass@localhost:5432/lr6"
$env:SQL_ECHO="true"
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

В другом терминале с активированным окружением:

```powershell
python -m app.seed
```

## Проверка GraphQL

Файлы с примерами находятся в `queries/`.

- `01_restaurants.graphql` — список ресторанов и меню;
- `02_order.graphql` — заказ со связанными данными (передать переменную `id`);
- `03_orders_by_status.graphql` — список заказов по состоянию (передать `status` как `ACCEPTED`);
- `04_query_a.graphql` — запрос A для сравнения SQL-запросов до и после DataLoader;
- `05_create_order.graphql` — создание заказа (передать переменную `input`);
- `06_subscription.graphql` — подписка на изменение заказа (передать `orderId`).

### Пример переменных для создания заказа

После заполнения базы в чистом томе PostgreSQL обычно доступны ресторан с ID `1` и его блюдо с ID `1`:

```json
{
  "input": {
    "restaurantId": "1",
    "customerName": "Иван Петров",
    "deliveryAddress": "Новосибирск, ул. Ленина, 10",
    "items": [
      {"dishId": "1", "quantity": 2}
    ]
  }
}
```

Если базу заполняли ранее, используйте идентификаторы, возвращённые запросом `restaurants`.

### Основной путь заказа

Выполнить мутации последовательно, подставляя ID созданного заказа:

```graphql
mutation { acceptOrder(id: "101") { id status } }
```

```graphql
mutation { markOrderReady(id: "101") { id status } }
```

```graphql
mutation { markOrderDelivered(id: "101") { id status } }
```

ID `101` приведён только как пример — используйте фактический ID ответа `createOrder`.

### Проверка подписки

Откройте GraphiQL в двух вкладках. В первой выполните подписку:

```graphql
subscription {
  orderStatusChanged(orderId: "101") {
    id
    status
    total
  }
}
```

Во второй последовательно выполните мутации изменения состояния этого заказа. Подписка должна передать начальное состояние, последующие события и завершиться после `DELIVERED` или `CANCELLED`.

## Подсчёт SQL-запросов

В проекте включено журналирование SQLAlchemy через переменную `SQL_ECHO` (по умолчанию `true`). Перед каждым запуском запроса A отметьте начало нового фрагмента журнала. Подсчитывайте только строки с SQL-операциями `SELECT`, `INSERT`, `UPDATE` и `DELETE`; `BEGIN`, `COMMIT`, `ROLLBACK` и строки параметров не учитываются.

Проведите три измерения — для `CANCELLED`, `READY` и без фильтра — сначала на версии связанных полей без DataLoader, затем с DataLoader. В этой сборке реализован вариант с DataLoader. Для измерения варианта без загрузчиков временно замените вызовы `info.context[...].load(...)` в обработчиках связанных полей соответствующими функциями `db.get_restaurant`, `db.get_items`, `db.get_dish`, перезапустите API и повторите запрос A. После измерений верните DataLoader-вариант.

Числа запросов зависят от фактического состава ответов и должны быть записаны в таблицу отчёта по журналу работающего приложения.

## Ограничения реализации

- События подписки хранятся в памяти одного процесса. Поэтому Uvicorn запускается с `--workers 1`, как требует методичка.
- Проект демонстрационный: аутентификация, авторизация, платёжная интеграция и внешний брокер сообщений не входят в задание лабораторной.
- Для реального развертывания необходимо заменить учебные пароли и ограничить доступ к PostgreSQL.
