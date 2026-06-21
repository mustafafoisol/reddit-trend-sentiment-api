"""Central configuration read from environment variables.

Docker Compose injects these; locally they fall back to sensible defaults.
Services reach each other by their compose service name (e.g. host "postgres").
"""
import os


def _url() -> str:
    user = os.getenv("POSTGRES_USER", "reddit")
    password = os.getenv("POSTGRES_PASSWORD", "reddit")
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "reddit")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


POSTGRES_DSN = _url()
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
