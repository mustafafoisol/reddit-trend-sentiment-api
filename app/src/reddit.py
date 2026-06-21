"""Reddit access via PRAW (read-only mode).

Credentials come from the environment. The client is built lazily so that
importing this module never fails when creds are absent (e.g. during tests).
"""
import os

import praw

_client = None


def get_client() -> praw.Reddit:
    """Return a cached read-only PRAW client, building it on first use."""
    global _client
    if _client is None:
        _client = praw.Reddit(
            client_id=os.getenv("REDDIT_CLIENT_ID"),
            client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
            user_agent=os.getenv("REDDIT_USER_AGENT", "reddit-trends/0.1"),
        )
        # No username/password supplied -> read-only application access.
        _client.read_only = True
    return _client


def fetch_posts(subreddit: str, limit: int = 25) -> list[dict]:
    """Fetch the newest posts from a subreddit as plain dicts."""
    posts = []
    for submission in get_client().subreddit(subreddit).new(limit=limit):
        posts.append(
            {
                "id": submission.id,
                "title": submission.title,
                "selftext": submission.selftext,
                "score": submission.score,
                "num_comments": submission.num_comments,
                "created_utc": float(submission.created_utc),
                "permalink": str(submission.permalink),
            }
        )
    return posts
