import os

# Make the simulated payment fast and always successful in tests
os.environ["PAYMENT_MIN_DELAY"] = "0"
os.environ["PAYMENT_MAX_DELAY"] = "0"
os.environ["PAYMENT_FAILURE_RATE"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["student_id"] == "20222022788"


def test_list_events():
    r = client.get("/events")
    assert r.status_code == 200
    ids = [e["id"] for e in r.json()]
    assert "rock-night" in ids


def test_unknown_event_returns_404():
    assert client.get("/events/no-such-event").status_code == 404


def test_book_and_pay():
    r = client.post("/events/jazz-evening/book", json={"seat": "a1", "customer": "Test User"})
    assert r.status_code == 201
    booking = r.json()
    assert booking["seat"] == "A1"
    assert booking["status"] == "reserved"
    assert "A1" not in client.get("/events/jazz-evening").json()["free_seats"]

    r = client.post(f"/bookings/{booking['id']}/pay")
    assert r.status_code == 200
    assert r.json()["status"] == "paid"

    # paying twice is rejected
    assert client.post(f"/bookings/{booking['id']}/pay").status_code == 409


def test_seat_cannot_be_booked_twice():
    body = {"seat": "B5", "customer": "First"}
    assert client.post("/events/rock-night/book", json=body).status_code == 201
    assert client.post("/events/rock-night/book", json=body).status_code == 409


def test_invalid_seat_and_body():
    assert client.post("/events/tech-talk/book", json={"seat": "Z99", "customer": "Ali"}).status_code == 400
    assert client.post("/events/tech-talk/book", json={"seat": "A1"}).status_code == 422


def test_unknown_booking_returns_404():
    assert client.get("/bookings/doesnotexist").status_code == 404


def test_metrics_exposed():
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "http_requests_total" in r.text
    assert "tickets_booked_total" in r.text
    assert "seats_available" in r.text


def test_home_page():
    r = client.get("/")
    assert r.status_code == 200
    assert "Eventix" in r.text
