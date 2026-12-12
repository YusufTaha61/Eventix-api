# Configuration explanation

Short explanation of the most important lines in each configuration file.

## 1. Packaging – `Dockerfile`

| Line | Why |
|---|---|
| `FROM python:3.13-slim` | Official, small Python base image (Debian slim) – smaller image, fewer packages to patch. |
| `ENV PYTHONUNBUFFERED=1` | Python writes output immediately, so logs show up in `docker logs` without delay. |
| `COPY requirements.txt .` then `RUN pip install ...` | Dependencies are installed **before** the code is copied. Docker caches this layer, so changing code does not reinstall packages. |
| `COPY app ./app` | Only the application code goes into the image (tests/docs are excluded by `.dockerignore`). |
| `useradd ... && USER appuser` | The container does not run as root – a basic security practice. |
| `HEALTHCHECK ... /health` | Docker calls `/health` every 15 s and marks the container *unhealthy* after 3 failures. |
| `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", ...]` | Starts the web server; `0.0.0.0` makes it reachable from outside the container. |

## 2. Packaging – `docker-compose.yml`

| Line | Why |
|---|---|
| `build: .` + `image: ghcr.io/...` | Build the app from the local Dockerfile and tag it with the same name the pipeline pushes to GHCR. |
| `ports: "8000:8000"` | `host:container` – opens the service on the laptop. |
| `LOG_FILE: /var/log/app/app.log` | Tells the app to also write its JSON logs to a file. |
| `volumes: app-logs:/var/log/app` | A named volume shared by the **app** (writes) and **Alloy** (reads, `:ro`). This is how logs leave the app container. |
| `./prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro` | Our config file is mounted into the official image, read-only. |
| `targets: ["app:8000"]` (in prometheus.yml) works because… | Compose puts all services on one network where the **service name is the DNS name**. |
| `GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:-admin}` | Password comes from the environment / `.env` (git-ignored), not from the repository. |
| `depends_on` | Start order: app before Prometheus, Loki before Alloy and Grafana. |
| `volumes:` (bottom) | Named volumes keep Prometheus/Loki/Grafana data when containers are recreated. |

## 3. CI/CD – `.github/workflows/ci.yml`

| Line | Why |
|---|---|
| `on: push / pull_request / workflow_dispatch` | Run on every push to `main`, on pull requests, and manually from the Actions tab. |
| `jobs.build-and-test` | **Build** (`pip install`) and **test** (`pytest -v`) stages on a fresh `ubuntu-latest` runner. |
| `actions/setup-python` with `cache: pip` | Installs Python 3.13 and caches downloaded packages between runs. |
| `needs: build-and-test` | The **package** job only runs if the tests passed. |
| `permissions: packages: write` | Gives the automatic `GITHUB_TOKEN` the right to push images to GHCR. |
| `IMAGE=${IMAGE,,}` | GHCR image names must be lowercase (`YusufTaha61` → `yusuftaha61`). |
| `docker build -t $IMAGE:${{ github.sha }} -t $IMAGE:latest .` | Two tags: the commit SHA (exact, traceable version) and `latest`. |
| Smoke test step | Starts the built image and calls `/health` – proves the image actually runs. |
| `docker login ghcr.io ... --password-stdin` with `secrets.GITHUB_TOKEN` | Token is created by GitHub for each run, so no password is stored in the repo. |
| `if: github.event_name != 'pull_request'` | Pull requests are tested and built, but not pushed. |

## 4. Monitoring – application metrics (`app/main.py`)

| Metric | Type | Meaning |
|---|---|---|
| `http_requests_total{method,path,status}` | Counter | Number of requests; used for request rate and error rate. |
| `http_request_duration_seconds{method,path}` | Histogram | Response time in buckets (0.01 … 5 s); used for p50/p95. |
| `tickets_booked_total{event}` | Counter | Business metric: seats booked per event. |
| `payments_total{result}` | Counter | Payment attempts, `result` = `success` or `failed`. |
| `seats_available{event}` | Gauge | Current number of free seats per event (goes up and down). |

The middleware uses the **route template** (`/events/{event_id}`, `/bookings/{booking_id}/pay`) as the `path` label, not the real path, so every new booking id does not create a new time series (avoids high cardinality).

## 5. Monitoring – `prometheus/prometheus.yml`

| Line | Why |
|---|---|
| `scrape_interval: 5s` | Prometheus pulls `/metrics` every 5 seconds (short, so the demo reacts quickly). |
| `evaluation_interval: 5s` | Alert rules are evaluated every 5 seconds. |
| `rule_files: - /etc/prometheus/alert_rules.yml` | Loads the alert rules. |
| `job_name: eventix` | Becomes the `job` label on every scraped series (`up{job="eventix"}`). |
| `metrics_path: /metrics`, `targets: ["app:8000"]` | Where to scrape. |
| `labels: student_id: "20222022788"` | Extra label attached to all scraped metrics. |

## 6. Monitoring – `prometheus/alert_rules.yml`

| Rule | Expression | Meaning |
|---|---|---|
| `HighErrorRate` | `sum(rate(...{status=~"5.."}[1m])) / sum(rate(...[1m])) > 0.05` | More than 5 % of requests in the last minute returned 5xx. |
| `SlowResponses` | `histogram_quantile(0.95, ...) > 1` | 95 % of requests should finish in under 1 s. |
| `AppDown` | `up{job="eventix"} == 0` | Prometheus could not scrape the app. |
| `for: 30s` | | The condition must stay true for 30 s before the alert *fires* (avoids alerts on short spikes; before that it is *pending*). |

## 7. Monitoring – Grafana provisioning

| File / line | Why |
|---|---|
| `datasources.yml` → `url: http://prometheus:9090`, `url: http://loki:3100` | Grafana connects to both tools by their compose service names. |
| `access: proxy` | The Grafana server makes the query, not the browser. |
| `uid: prometheus` / `uid: loki` | Fixed IDs so the dashboard JSON can refer to the data sources. |
| `dashboards.yml` → `path: /var/lib/grafana/dashboards` | Grafana loads every dashboard JSON in that folder at start-up (dashboards as code). |
| `eventix.json` → `"title": "Eventix API - Yusuf Taha Çebi 20222022788"` | Name and student ID visible in every screenshot. |

Dashboard panels:

| Panel | Query |
|---|---|
| Requests / second | `sum(rate(http_requests_total[1m]))` |
| Error rate (5xx) | 5xx rate ÷ total rate, red above 5 % |
| Tickets booked | `sum(tickets_booked_total)` |
| App up | `up{job="eventix"}` |
| Request rate by endpoint and status | `sum by (path, status) (rate(http_requests_total[1m]))` |
| Response time p50 / p95 | `histogram_quantile(0.50/0.95, sum by (le) (rate(..._bucket[1m])))` |
| Payments per second | `sum by (result) (rate(payments_total[1m]))` |
| Free seats per event | `seats_available` |
| All logs / Error logs (Loki) | `{job="eventix"} \| json` and `{job="eventix", level="error"}` |

`rate(x[1m])` = per-second increase of a counter over the last minute.

## 8. Logging – application (`app/logging_config.py`)

Every log line is a JSON object, for example:

```json
{"time": "2026-12-12T18:20:39Z", "level": "error", "logger": "eventix",
 "message": "event not found", "student": "Yusuf Taha Çebi", "student_id": "20222022788",
 "event_id": "no-such-event"}
```

* `info` – normal requests, seat booked, payment completed
* `warning` – seat already taken (409), invalid seat, unknown booking, slow payment (> 1 s), 4xx responses
* `error` – unknown event (404), payment provider failure (502), 5xx responses

Logs go to **stdout** (`docker compose logs app`) and to **/var/log/app/app.log** (read by Alloy).

## 9. Logging – `loki/loki-config.yml`

| Line | Why |
|---|---|
| `auth_enabled: false` | Single tenant; no auth needed on a local demo. |
| `http_listen_port: 3100` | Port where Alloy pushes logs and Grafana queries them. |
| `replication_factor: 1`, `kvstore: inmemory` | Only one Loki process, so no cluster coordination is needed. |
| `storage: filesystem` | Chunks and index are stored on the local disk (`loki-data` volume). |
| `schema_config ... store: tsdb, schema: v13` | Current recommended index format for Loki 3.x. |
| `period: 24h` | One index file per day. |
| `retention_period: 168h` | Keep logs for 7 days. |

## 10. Logging – `alloy/config.alloy`

Grafana Alloy is Grafana's current log/metric collector (it replaces Promtail, which reached end-of-life). The config is a small pipeline of components:

| Block | Why |
|---|---|
| `local.file_match "app_logs"` | Which files: `/var/log/app/*.log`; also adds the label `job="eventix"`. |
| `loki.source.file "app"` | Tails the files and forwards each new line. |
| `loki.process "app"` → `stage.json` | Parses the JSON line and extracts `level` and `student_id`. |
| `stage.labels` | Turns them into Loki labels, so `{level="error"}` works as a filter. Only low-cardinality fields become labels; the rest is searched with `\| json`. |
| `loki.write "local"` → `url = "http://loki:3100/loki/api/v1/push"` | Sends the logs to Loki. |

## 11. Application settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `PAYMENT_MIN_DELAY` / `PAYMENT_MAX_DELAY` | `0.3` / `1.5` | Simulated payment provider delay in seconds (slow request demo). |
| `PAYMENT_FAILURE_RATE` | `0.1` | Probability that a payment fails with 502 (error demo). Tests set it to 0. |
| `LOG_FILE` | – | If set, logs are also written to this file (read by Alloy). |
| `LOG_LEVEL` | `INFO` | Minimum log level. |
