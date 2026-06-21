"""Persistence for tracked subreddits and trend snapshots (psycopg 3 sync)."""
import json

import psycopg

from .config import POSTGRES_DSN


def init_schema() -> None:
    """Create the tables this service needs if they do not yet exist."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tracked_subreddits (
                    name TEXT PRIMARY KEY,
                    added_at TIMESTAMPTZ DEFAULT now()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS trend_snapshots (
                    id BIGSERIAL PRIMARY KEY,
                    subreddit TEXT,
                    captured_at TIMESTAMPTZ DEFAULT now(),
                    post_count INT,
                    avg_sentiment DOUBLE PRECISION,
                    top_keywords JSONB
                )
                """
            )


def add_tracked(name: str) -> None:
    """Start tracking a subreddit (no-op if already tracked)."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO tracked_subreddits (name) VALUES (%s) "
                "ON CONFLICT (name) DO NOTHING",
                (name,),
            )


def remove_tracked(name: str) -> None:
    """Stop tracking a subreddit."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tracked_subreddits WHERE name = %s", (name,))


def list_tracked() -> list[str]:
    """Return all tracked subreddit names, alphabetically."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM tracked_subreddits ORDER BY name")
            return [row[0] for row in cur.fetchall()]


def save_snapshot(
    subreddit: str,
    post_count: int,
    avg_sentiment: float,
    top_keywords: list,
) -> None:
    """Persist one trend snapshot for a subreddit."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO trend_snapshots "
                "(subreddit, post_count, avg_sentiment, top_keywords) "
                "VALUES (%s, %s, %s, %s)",
                (subreddit, post_count, avg_sentiment, json.dumps(top_keywords)),
            )


def get_latest_trends(subreddit: str) -> dict | None:
    """Return the most recent snapshot for a subreddit, or None."""
    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, subreddit, captured_at, post_count, "
                "avg_sentiment, top_keywords "
                "FROM trend_snapshots WHERE subreddit = %s "
                "ORDER BY captured_at DESC LIMIT 1",
                (subreddit,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            return {
                "id": row[0],
                "subreddit": row[1],
                "captured_at": row[2].isoformat() if row[2] else None,
                "post_count": row[3],
                "avg_sentiment": row[4],
                "top_keywords": row[5],
            }
