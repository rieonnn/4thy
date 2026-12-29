FROM python:3.12-slim AS app
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
# Prometheus
FROM prom/prometheus:v3.5.0 AS prometheus

COPY prometheus/prometheus.yml /etc/prometheus/prometheus.yml
COPY prometheus/alerts.yml /etc/prometheus/alerts.yml
# Grafana
FROM grafana/grafana:12.1.0 AS grafana

COPY grafana/provisioning/ /etc/grafana/provisioning/
COPY grafana/dashboards/ /opt/grafana/dashboards/
