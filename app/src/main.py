"""Reddit Trend & Sentiment API.

Milestone A: minimal FastAPI service.
Milestone B: Postgres + Redis connectivity via /health/deep.
Milestone C: track subreddits + serve trend snapshots.
Milestones D/E: JSON logging -> Loki, traces -> Tempo, /metrics -> Prometheus.
"""
from fastapi import FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel

from . import cache, db, storage
from .logging_conf import configure_logging
from .telemetry import setup_tracing

# Configure JSON logging at import time so even startup logs are structured.
configure_logging()

app = FastAPI(title="Reddit Trend & Sentiment API", version="0.3.0")

# Wire up tracing (OTLP -> Alloy -> Tempo) and metrics (/metrics for Prometheus).
setup_tracing(app)
Instrumentator().instrument(app).expose(app)


class TrackBody(BaseModel):
    subreddit: str


@app.on_event("startup")
def _on_startup():
    """Ensure the database schema exists before serving requests."""
    storage.init_schema()


@app.get("/health")
def health():
    """Liveness check — confirms the API process is up."""
    return {"status": "ok", "service": "api", "milestone": "E"}


@app.get("/health/deep")
def health_deep():
    """Readiness check — confirms Postgres and Redis are reachable."""
    checks = {}
    healthy = True

    try:
        checks["postgres"] = "ok" if db.ping() else "unhealthy"
    except Exception as exc:  # noqa: BLE001 - report any failure to the caller
        checks["postgres"] = f"error: {exc}"
        healthy = False

    try:
        checks["redis"] = "ok" if cache.ping() else "unhealthy"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"error: {exc}"
        healthy = False

    return {"status": "ok" if healthy else "degraded", "checks": checks}


@app.post("/track")
def track(body: TrackBody):
    """Start tracking a subreddit."""
    storage.add_tracked(body.subreddit)
    return {"status": "tracking", "subreddit": body.subreddit}


@app.delete("/track/{name}")
def untrack(name: str):
    """Stop tracking a subreddit."""
    storage.remove_tracked(name)
    return {"status": "removed", "subreddit": name}


@app.get("/subreddits")
def subreddits():
    """List all tracked subreddits."""
    return {"subreddits": storage.list_tracked()}


@app.get("/subreddits/{name}/trends")
def subreddit_trends(name: str):
    """Return the latest trend snapshot for a subreddit (404 if none)."""
    trends = storage.get_latest_trends(name)
    if trends is None:
        raise HTTPException(status_code=404, detail="No trends for that subreddit")
    return trends


@app.get("/")
def root():
    return {"message": "Reddit Trend & Sentiment API. See /docs for the API."}
