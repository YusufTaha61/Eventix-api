# Eventix API

A small **event ticket booking API** (Python / FastAPI): list events, book a seat, pay for the
booking. It is packaged, deployed and observed with widely used free tools. Built for the ESOF401 *Software Deployment and Maintenance* final assignment.

**Student:** Yusuf Taha Çebi · **ID:** 20222022788

| Phase | Tool |
|---|---|
| Packaging | Docker + Docker Compose |
| Deployment (CI/CD) | GitHub Actions → GitHub Container Registry (GHCR) |
| Monitoring | Prometheus + Grafana (dashboard + alert rules) |
| Logging (bonus) | Grafana Loki + Grafana Alloy |

## Architecture

![Architecture diagram](docs/architecture.png)

Text version:

```
 developer ──git push──► GitHub ──► GitHub Actions: build → test → package → push ──► GHCR
                                                                                       │ image
 ┌──────────────────────────── docker compose ─────────────────────────────────────────▼──┐
 │                                                                                         │
 │  traffic ──HTTP──► Eventix API :8000 ──/metrics◄──scrape── Prometheus :9090 ──┐        │
 │                        │                                     (alert rules)     │        │
 │                        └─ JSON log file ──► Alloy ──push──► Loki :3100 ────────┤        │
 │                                                                                ▼        │
 │                                                                     Grafana :3000       │
 │                                                                     (dashboard, logs)   │
 └─────────────────────────────────────────────────────────────────────────────────────────┘
```

## API

| Method | Path | Description |
|---|---|---|
| GET | `/` | Simple web page: browse events, click a seat to book and pay |
| GET | `/events` | List events with the number of free seats |
| GET | `/events/{event_id}` | One event and its free seats (unknown id → 404, error log) |
| POST | `/events/{event_id}/book` | Body `{"seat": "A1", "customer": "Ali"}` → booking (seat taken → 409, warning log) |
| POST | `/bookings/{booking_id}/pay` | Simulated payment: 0.3–1.5 s delay, ~10 % fail with 502 (error log) |
| GET | `/bookings/{booking_id}` | Show a booking |
| GET | `/health` | Health check |
| GET | `/metrics` | Prometheus metrics |

Sample events: `rock-night`, `jazz-evening`, `tech-talk`. Data is kept in memory and reset on restart.

Interactive API docs: http://localhost:8000/docs

## Run everything

Requirements: Docker Desktop (or Docker Engine + Compose v2), about 8 GB RAM.

```bash
git clone https://github.com/YusufTaha61/eventix-api.git
cd eventix-api
cp .env.example .env            # optional: change the Grafana password
docker compose up -d --build
docker compose ps               # all 5 containers should be "Up"
```

On Windows you can also double-click **`start-eventix.bat`**: it starts Docker Desktop if needed,
runs `docker compose up -d --build`, waits for `/health` and opens the app and the dashboard.

| Service | URL | Login |
|---|---|---|
| App (web page) | http://localhost:8000 | – |
| API docs | http://localhost:8000/docs | – |
| Prometheus | http://localhost:9090 (Status → Targets, Alerts) | – |
| Grafana | http://localhost:3000 | admin / value from `.env` (default `admin`) |
| Loki (API only) | http://localhost:3100/ready | – |
| Alloy UI | http://localhost:12345 | – |

The Grafana dashboard **"Eventix API - Yusuf Taha Çebi 20222022788"** is loaded automatically
(Dashboards → Eventix).

### Generate traffic

```bash
python scripts/generate_traffic.py --seconds 120               # browse, book, pay + some 404/409/502
```

**Alert demo (payment provider outage):**

```bash
PAYMENT_FAILURE_RATE=0.7 docker compose up -d app        # Windows PowerShell: $env:PAYMENT_FAILURE_RATE=0.7; docker compose up -d app
python scripts/generate_traffic.py --seconds 90 --error-burst
# Prometheus → Alerts: HighErrorRate goes Pending → Firing
docker compose up -d app                                 # back to normal (10 % failures)
```

The script only uses the Python standard library. Without Python on the host, run it in a container:

```bash
docker compose run --rm traffic --seconds 120
docker compose run --rm --no-deps traffic --seconds 90 --error-burst   # --no-deps: keep the app running with the outage setting
```

### Try it by hand

```bash
curl localhost:8000/events
curl -X POST localhost:8000/events/rock-night/book -H "Content-Type: application/json" -d '{"seat":"A1","customer":"Ali"}'
curl -X POST localhost:8000/events/rock-night/book -H "Content-Type: application/json" -d '{"seat":"A1","customer":"Veli"}'  # 409
curl -X POST localhost:8000/bookings/<booking_id>/pay
curl localhost:8000/events/unknown   # 404 + error log
```

### Search logs in Grafana

Grafana → Explore → data source **Loki**:

```
{job="eventix"}                                   # all logs
{job="eventix", level="error"}                    # filter by level (info / warning / error)
{job="eventix"} |= "seat already taken"           # text search
{job="eventix"} | json | event_id="rock-night"    # search inside the JSON fields
```

### Stop

```bash
docker compose down        # keep data
docker compose down -v     # also delete stored metrics, logs and dashboards state
```

## Run tests locally (without Docker)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -v
uvicorn app.main:app --reload
```

## CI/CD

`.github/workflows/ci.yml` runs on every push to `main`:

1. **build** – install dependencies
2. **test** – `pytest`
3. **package** – `docker build`, start the container and check `/health`
4. **push** – push `ghcr.io/yusuftaha61/eventix-api:latest` and `:<commit-sha>` to GHCR

The registry login uses the automatic `GITHUB_TOKEN`; no secret is stored in the repository.

## Project layout

```
app/                    FastAPI application (main.py) and JSON logging
tests/                  pytest tests
scripts/                traffic generator
Dockerfile              application image
docker-compose.yml      app + Prometheus + Loki + Alloy + Grafana
prometheus/             scrape config and alert rules
loki/                   Loki config
alloy/                  log shipper config
grafana/                provisioned data sources and dashboard
.github/workflows/      CI/CD pipeline
docs/                   configuration explanation
```

See [docs/configuration.md](docs/configuration.md) for a line-by-line explanation of the key configuration.
