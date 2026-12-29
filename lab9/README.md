# Лабораторная работа № 9 — телеметрия кофейни

Запуск: `docker compose up --build -d`
Проверка контейнеров: `docker compose ps`

Интерфейсы:
- FastAPI: http://localhost:8000/docs
- Prometheus targets: http://localhost:9090/targets
- Grafana: http://localhost:3000 (admin / admin)

Создать не менее пяти заказов через POST /orders и завершить не менее трёх через POST /orders/{order_id}/complete.
Логи: `docker compose logs app`.

PromQL:
- RPS: `sum by (path) (rate(http_requests_total[1m]))`
- Ошибки, %: `100 * (sum(increase(http_requests_total{status=~"5.."}[5m])) or vector(0)) / sum(increase(http_requests_total[5m]))`
- P95, с: `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{method="POST",path="/orders"}[5m])))`

Остановка: `docker compose down`
