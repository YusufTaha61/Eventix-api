"""Generate realistic traffic for Eventix API, including some errors.

Usage:
  python scripts/generate_traffic.py [--url http://localhost:8000] [--seconds 120] [--error-burst]

For the alert demo, start the app with a payment outage first:
  PAYMENT_FAILURE_RATE=0.7 docker compose up -d app

Mix: list/view events, book seats (some already taken -> 409 warning),
pay for bookings (slow, sometimes 502 error), unknown events (404 error).
Uses only the Python standard library, so nothing has to be installed.
"""
import argparse
import json
import random
import time
import urllib.error
import urllib.request

EVENTS = ["rock-night", "jazz-evening", "tech-talk"]
NAMES = ["Ayse", "Mehmet", "Zeynep", "Can", "Elif", "Burak"]


def call(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--seconds", type=int, default=120)
    p.add_argument("--error-burst", action="store_true",
                   help="mostly book + pay, so payment failures (502) make the HighErrorRate alert fire")
    args = p.parse_args()
    base = args.url.rstrip("/")

    unpaid, counts = [], {}
    end = time.time() + args.seconds
    while time.time() < end:
        r = random.random()
        if args.error_burst:
            r = random.choice([0.6, 0.8, 0.8])        # book or pay only
        event = random.choice(EVENTS)
        if r < 0.30:                                   # browse
            status, _ = call("GET", f"{base}/events")
        elif r < 0.50:
            status, _ = call("GET", f"{base}/events/{event}")
        elif r < 0.75:                                 # book a random seat (may be taken -> 409)
            status, data = call("GET", f"{base}/events/{event}")
            seats = (data or {}).get("free_seats") or ["A1"]
            seat = random.choice(seats) if random.random() < 0.8 else "A1"
            status, data = call("POST", f"{base}/events/{event}/book",
                                {"seat": seat, "customer": random.choice(NAMES)})
            if status == 201:
                unpaid.append(data["id"])
        elif r < 0.90 and unpaid:                      # pay (slow, sometimes 502)
            booking_id = unpaid.pop(0)
            status, _ = call("POST", f"{base}/bookings/{booking_id}/pay")
            if status == 502:
                unpaid.append(booking_id)              # retry later
        elif r < 0.95:                                 # unknown booking -> 404 warning
            status, _ = call("GET", f"{base}/bookings/unknown{random.randint(1, 99)}")
        else:                                          # unknown event -> 404 error log
            status, _ = call("GET", f"{base}/events/no-such-event-{random.randint(1, 9)}")
        counts[status] = counts.get(status, 0) + 1
        time.sleep(random.uniform(0.05, 0.3))

    print("Responses by status code:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
