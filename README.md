# Reddit Trend & Sentiment API

A small, fully-instrumented API that tracks subreddits, pulls posts in a background
worker, computes sentiment + keyword trends, and ships **logs, traces, and metrics**
to a Grafana observability stack. Built as a first "real" Docker project.

## Architecture

```
        Grafana (UI, :3000)  ── datasources ──> Loki / Tempo / Prometheus
                                                   ^        ^        ^
   logs+traces via Alloy (:4317 OTLP, docker logs)│        │        │ scrape /metrics
                                                   │        │        │
   api (:8000) ──┐                                 │        │        │
   worker ───────┴── Reddit API   Postgres   Redis ┘────────┘────────┘
```

| Service | Port | Role |
|---|---|---|
| api | 8000 | FastAPI REST API |
| worker | — | Background poller (same image, `python -m src.worker`) |
| postgres | — | Stores tracked subreddits + trend snapshots |
| redis | — | Cache |
| grafana | 3000 | Dashboards + trace/log/metric correlation (anonymous admin) |
| prometheus | 9090 | Metrics |
| loki | 3100 | Logs |
| tempo | 3200 | Traces |
| alloy | 4317/4318/12345 | Collector: container logs → Loki, OTLP traces → Tempo |

## Quick start

```bash
cp .env.example .env          # then add your Reddit creds (see below)
docker compose up -d --build  # start everything
docker compose ps             # all services should be Up / healthy
```

Open Grafana at http://localhost:3000 (no login). Explore → pick Loki, Tempo, or Prometheus.

### Reddit credentials (for real trend data)
The worker returns `401` until you add credentials. Create a **script** app at
https://www.reddit.com/prefs/apps and fill these in `.env`:

```
REDDIT_CLIENT_ID=...
REDDIT_CLIENT_SECRET=...
REDDIT_USER_AGENT=reddit-trend-api/0.1 by your_username
```

Then `docker compose up -d worker` to restart it.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/health/deep` | Checks Postgres + Redis |
| POST | `/track` | Body `{"subreddit":"python"}` — start tracking |
| DELETE | `/track/{name}` | Stop tracking |
| GET | `/subreddits` | List tracked |
| GET | `/subreddits/{name}/trends` | Latest snapshot (404 if none yet) |
| GET | `/metrics` | Prometheus metrics |
| GET | `/docs` | Swagger UI |

```bash
curl -X POST localhost:8000/track -H "Content-Type: application/json" -d '{"subreddit":"python"}'
curl localhost:8000/subreddits/python/trends   # populated after a worker poll
```

## Tests

```bash
docker compose run --rm --no-deps api python -m pytest tests/ -q
```

## How it was built (milestones)

- **A** — FastAPI in one container (`/health`).
- **B** — add Postgres + Redis, `/health/deep` connectivity check.
- **C** — Reddit client (PRAW), VADER sentiment + keyword analysis, background worker, track/trends endpoints.
- **D** — structured JSON logging → Alloy → Loki.
- **E** — OpenTelemetry traces → Tempo, `/metrics` → Prometheus, Grafana dashboards, trace↔log correlation.

## Useful commands

```bash
docker compose logs -f worker     # watch the poller
docker compose logs -f api
docker compose down               # stop (keeps volumes/data)
docker compose down -v            # stop + delete all data
```
