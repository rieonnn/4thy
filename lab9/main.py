import asyncio, json, logging, sys, time, uuid
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from prometheus_client import Counter, Gauge, Histogram, CONTENT_TYPE_LATEST, generate_latest

app = FastAPI(title="Coffee Shop API")
PRICES = {"espresso": 150, "cappuccino": 220, "tea": 120}
orders: dict[str, dict] = {}

class OrderRequest(BaseModel):
    drink: str
    quantity: int = Field(ge=1, le=10)

async def process_payment() -> bool:
    await asyncio.sleep(0.2)
    return True

class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "extra_fields", {}))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)

def setup_logger(name="coffee_app"):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger

logger = setup_logger()
HTTP_REQUESTS_TOTAL = Counter("http_requests_total", "Total HTTP requests", ["method", "path", "status"])
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds", "HTTP request duration",
    ["method", "path"], buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5)
)
ORDERS_CREATED_TOTAL = Counter("orders_created_total", "Created orders", ["drink"])
ORDERS_IN_PROGRESS = Gauge("orders_in_progress", "Orders currently in progress")

@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path in {"/metrics", "/health"}:
        return await call_next(request)
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - started
        route = request.scope.get("route")
        path = route.path if route is not None else "unmatched"
        HTTP_REQUESTS_TOTAL.labels(request.method, path, str(status_code)).inc()
        HTTP_REQUEST_DURATION.labels(request.method, path).observe(duration)

@app.post("/orders", status_code=201)
async def create_order(order: OrderRequest):
    if order.drink not in PRICES:
        raise HTTPException(status_code=422, detail="Unknown drink")
    order_id = str(uuid.uuid4())
    if not await process_payment():
        logger.error("payment_failed", extra={"extra_fields": {"order_id": order_id}})
        raise HTTPException(status_code=500, detail="Payment failed")
    result = {
        "id": order_id, "drink": order.drink, "quantity": order.quantity,
        "total": PRICES[order.drink] * order.quantity, "status": "in_progress"
    }
    orders[order_id] = result
    ORDERS_CREATED_TOTAL.labels(order.drink).inc()
    ORDERS_IN_PROGRESS.inc()
    logger.info("order_created", extra={"extra_fields": {"order_id": order_id}})
    return result

@app.post("/orders/{order_id}/complete")
async def complete_order(order_id: str):
    if order_id not in orders:
        raise HTTPException(status_code=404, detail="Order not found")
    if orders[order_id]["status"] == "completed":
        raise HTTPException(status_code=409, detail="Order already completed")
    orders[order_id]["status"] = "completed"
    ORDERS_IN_PROGRESS.dec()
    logger.info("order_completed", extra={"extra_fields": {"order_id": order_id}})
    return orders[order_id]

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
