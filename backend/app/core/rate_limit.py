"""In-memory sliding-window HTTP rate limiter and SSE slot guard for Live Lab."""

from collections import defaultdict, deque
import threading
import time
from typing import Deque, Dict, Tuple
from fastapi import HTTPException, status


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by (bucket, actor_key)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._active_streams: Dict[str, int] = defaultdict(int)

    def check_and_record(
        self,
        bucket: str,
        actor_key: str,
        limit: int,
        window_seconds: float,
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, actor_key)
        with self._lock:
            dq = self._events[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_seconds - (now - dq[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {bucket} ({limit} requests per {int(window_seconds)}s).",
                    headers={"Retry-After": str(retry_after)},
                )
            dq.append(now)

    def acquire_stream_slot(self, actor_key: str, max_concurrent: int = 5) -> None:
        with self._lock:
            if self._active_streams[actor_key] >= max_concurrent:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Maximum concurrent SSE connections ({max_concurrent}) reached.",
                )
            self._active_streams[actor_key] += 1

    def release_stream_slot(self, actor_key: str) -> None:
        with self._lock:
            cur = self._active_streams.get(actor_key, 0)
            if cur <= 1:
                self._active_streams.pop(actor_key, None)
            else:
                self._active_streams[actor_key] = cur - 1

    def reset_all(self) -> None:
        with self._lock:
            self._events.clear()
            self._active_streams.clear()


rate_limiter = SlidingWindowRateLimiter()
