"""Eventix API - a small event ticket booking service.

Endpoints
  GET  /events                    list events with free seat counts
  GET  /events/{event_id}         one event and its free seats
  POST /events/{event_id}/book    book a seat (reserved until paid)
  POST /bookings/{booking_id}/pay pay for a booking (simulated, slow)
  GET  /bookings/{booking_id}     show a booking
  GET  /                          simple web page to browse events and book seats
  GET  /health                    health check (used by Docker and CI)
  GET  /metrics                   Prometheus metrics
"""
import os
import random
import time
import uuid
from datetime import datetime, timezone
from threading import Lock

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from app.logging_config import STUDENT_ID, STUDENT_NAME, setup_logging

APP_VERSION = "1.0.0"
# Simulated payment provider: delay range in seconds and failure probability
PAYMENT_MIN_DELAY = float(os.getenv("PAYMENT_MIN_DELAY", "0.3"))
PAYMENT_MAX_DELAY = float(os.getenv("PAYMENT_MAX_DELAY", "1.5"))
PAYMENT_FAILURE_RATE = float(os.getenv("PAYMENT_FAILURE_RATE", "0.1"))

log = setup_logging()
app = FastAPI(title=f"Eventix API - {STUDENT_NAME} {STUDENT_ID}", version=APP_VERSION)

# ---------------------------------------------------------------- metrics ---
REQUESTS = Counter("http_requests_total", "Total HTTP requests", ["method", "path", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)
TICKETS_BOOKED = Counter("tickets_booked_total", "Seats booked", ["event"])
PAYMENTS = Counter("payments_total", "Payment attempts", ["result"])  # success / failed
SEATS_AVAILABLE = Gauge("seats_available", "Free seats per event", ["event"])

# ---------------------------------------------------------------- storage ---
# In-memory data keeps the app small; it is reset when the container restarts.
_lock = Lock()


def _seats(rows: str, per_row: int) -> list[str]:
    return [f"{r}{n}" for r in rows for n in range(1, per_row + 1)]


EVENTS: dict[str, dict] = {
    "rock-night": {"name": "Rock Night", "venue": "Istanbul Arena", "date": "2027-01-15", "price": 750, "seats": _seats("ABCDEFGH", 25)},
    "jazz-evening": {"name": "Jazz Evening", "venue": "Ankara Concert Hall", "date": "2027-02-03", "price": 500, "seats": _seats("ABCD", 15)},
    "tech-talk": {"name": "Tech Talk 2027", "venue": "Izmir Expo", "date": "2027-03-10", "price": 0, "seats": _seats("ABCDEF", 20)},
}
_taken: dict[str, set[str]] = {event_id: set() for event_id in EVENTS}
_bookings: dict[str, dict] = {}


def _free_seats(event_id: str) -> list[str]:
    return [s for s in EVENTS[event_id]["seats"] if s not in _taken[event_id]]


def _update_seat_gauge(event_id: str) -> None:
    SEATS_AVAILABLE.labels(event_id).set(len(_free_seats(event_id)))


for _event_id in EVENTS:
    _update_seat_gauge(_event_id)


def _get_event(event_id: str) -> dict:
    event = EVENTS.get(event_id)
    if event is None:
        log.error("event not found", extra={"fields": {"event_id": event_id}})
        raise HTTPException(status_code=404, detail="event not found")
    return event


def _get_booking(booking_id: str) -> dict:
    booking = _bookings.get(booking_id)
    if booking is None:
        log.warning("booking not found", extra={"fields": {"booking_id": booking_id}})
        raise HTTPException(status_code=404, detail="booking not found")
    return booking


class BookingRequest(BaseModel):
    seat: str = Field(examples=["A1"])
    customer: str = Field(min_length=2, max_length=60, examples=["Ali Veli"])


# ------------------------------------------------------------- middleware ---
@app.middleware("http")
async def observe_requests(request: Request, call_next):
    """Measure every request: count, duration and one access log line."""
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start
        # Use the route template (/events/{event_id}) instead of the real path,
        # so each id does not create a new Prometheus time series.
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        if path != "/metrics":
            REQUESTS.labels(request.method, path, str(status)).inc()
            LATENCY.labels(request.method, path).observe(duration)
            level = "error" if status >= 500 else "warning" if status >= 400 else "info"
            getattr(log, level)(
                "request handled",
                extra={"fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status": status,
                    "duration_ms": round(duration * 1000, 2),
                }},
            )


# -------------------------------------------------------------- endpoints ---
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": APP_VERSION,
        "events": len(EVENTS),
        "bookings": len(_bookings),
        "student": STUDENT_NAME,
        "student_id": STUDENT_ID,
    }


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/events")
def list_events():
    return [
        {"id": eid, "name": e["name"], "venue": e["venue"], "date": e["date"],
         "price": e["price"], "free_seats": len(_free_seats(eid))}
        for eid, e in EVENTS.items()
    ]


@app.get("/events/{event_id}")
def get_event(event_id: str):
    event = _get_event(event_id)
    return {"id": event_id, **{k: v for k, v in event.items() if k != "seats"},
            "free_seats": _free_seats(event_id), "all_seats": event["seats"]}


@app.post("/events/{event_id}/book", status_code=201)
def book_seat(event_id: str, body: BookingRequest):
    event = _get_event(event_id)
    seat = body.seat.upper()
    if seat not in event["seats"]:
        log.warning("invalid seat", extra={"fields": {"event_id": event_id, "seat": seat}})
        raise HTTPException(status_code=400, detail=f"seat {seat} does not exist")

    with _lock:
        if seat in _taken[event_id]:
            log.warning("seat already taken", extra={"fields": {"event_id": event_id, "seat": seat}})
            raise HTTPException(status_code=409, detail=f"seat {seat} is already taken")
        _taken[event_id].add(seat)
        booking_id = uuid.uuid4().hex[:8]
        _bookings[booking_id] = {
            "id": booking_id, "event_id": event_id, "seat": seat,
            "customer": body.customer, "amount": event["price"],
            "status": "reserved", "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _update_seat_gauge(event_id)

    TICKETS_BOOKED.labels(event_id).inc()
    log.info("seat booked", extra={"fields": {"booking_id": booking_id, "event_id": event_id, "seat": seat}})
    return _bookings[booking_id]


@app.post("/bookings/{booking_id}/pay")
def pay_booking(booking_id: str):
    booking = _get_booking(booking_id)
    if booking["status"] == "paid":
        log.warning("booking already paid", extra={"fields": {"booking_id": booking_id}})
        raise HTTPException(status_code=409, detail="booking already paid")

    # Simulated call to an external payment provider: slow and sometimes failing
    delay = random.uniform(PAYMENT_MIN_DELAY, PAYMENT_MAX_DELAY)
    time.sleep(delay)
    if random.random() < PAYMENT_FAILURE_RATE:
        PAYMENTS.labels("failed").inc()
        log.error("payment provider failed",
                  extra={"fields": {"booking_id": booking_id, "delay_s": round(delay, 2)}})
        raise HTTPException(status_code=502, detail="payment provider error, please retry")

    booking["status"] = "paid"
    booking["paid_at"] = datetime.now(timezone.utc).isoformat()
    PAYMENTS.labels("success").inc()
    level = log.warning if delay > 1 else log.info
    level("payment completed" + (" (slow)" if delay > 1 else ""),
          extra={"fields": {"booking_id": booking_id, "amount": booking["amount"], "delay_s": round(delay, 2)}})
    return booking


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str):
    return _get_booking(booking_id)
