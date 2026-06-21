"""Redis access (sync client)."""
import redis

from .config import REDIS_URL

client = redis.Redis.from_url(REDIS_URL, socket_connect_timeout=3, decode_responses=True)


def ping() -> bool:
    """Return True if Redis responds to PING."""
    return client.ping()
