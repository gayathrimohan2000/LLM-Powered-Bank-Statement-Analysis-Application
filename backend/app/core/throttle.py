"""Failure counters for brute-force protection, shared through Redis so they hold across API processes.

If Redis is unreachable the counters fall back to this process's memory: protection weakens but logins keep working.
"""
import logging
import threading
import time

from app.core.config import get_settings

log = logging.getLogger(__name__)
_local: dict[str, list[float]] = {}
_lock = threading.Lock()
_client = None


def _redis():
    global _client
    if _client is None:
        import redis
        _client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1, socket_connect_timeout=1)
    return _client


def failures(key: str, window_s: int) -> int:
    try:
        r = _redis()
        r.zremrangebyscore(f"throttle:{key}", 0, time.time() - window_s)
        return int(r.zcard(f"throttle:{key}"))
    except Exception:  # noqa: BLE001
        with _lock:
            now = time.time()
            _local[key] = [t for t in _local.get(key, []) if now - t < window_s]
            return len(_local[key])


def record_failure(key: str, window_s: int) -> None:
    now = time.time()
    try:
        r = _redis()
        pipe = r.pipeline()
        pipe.zadd(f"throttle:{key}", {f"{now}:{id(pipe)}": now})
        pipe.expire(f"throttle:{key}", window_s)
        pipe.execute()
    except Exception as exc:  # noqa: BLE001
        log.warning("login throttle: Redis unavailable (%s); using in-process counters", exc.__class__.__name__)
        with _lock:
            _local.setdefault(key, []).append(now)


def clear(key: str) -> None:
    try:
        _redis().delete(f"throttle:{key}")
    except Exception:  # noqa: BLE001
        pass
    with _lock:
        _local.pop(key, None)
