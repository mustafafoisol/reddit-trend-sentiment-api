"""Postgres access via psycopg 3 (sync)."""
import psycopg

from .config import POSTGRES_DSN


def ping() -> bool:
    """Return True if Postgres answers a trivial query."""
    with psycopg.connect(POSTGRES_DSN, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            return cur.fetchone() == (1,)
