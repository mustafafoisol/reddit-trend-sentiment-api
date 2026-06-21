"""Background poller: periodically snapshots trends for tracked subreddits.

Run as: python -m src.worker
"""
import os
import time

from . import storage
from .analysis import analyze_sentiment, extract_keywords
from .reddit import fetch_posts

POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "60"))


def poll_once() -> None:
    """Snapshot every tracked subreddit one time."""
    for name in storage.list_tracked():
        try:
            posts = fetch_posts(name)
            texts = [f"{p['title']} {p['selftext']}" for p in posts]
            if texts:
                avg_sentiment = sum(analyze_sentiment(t) for t in texts) / len(texts)
            else:
                avg_sentiment = 0.0
            keywords = extract_keywords(texts)
            storage.save_snapshot(name, len(posts), avg_sentiment, keywords)
            print(
                f"[worker] r/{name}: {len(posts)} posts, "
                f"avg_sentiment={avg_sentiment:.3f}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            print(f"[worker] error polling r/{name}: {exc}", flush=True)


def main() -> None:
    """Initialise schema, then poll forever on a fixed interval."""
    storage.init_schema()
    print(
        f"[worker] started; polling every {POLL_INTERVAL_SECONDS}s",
        flush=True,
    )
    while True:
        poll_once()
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
