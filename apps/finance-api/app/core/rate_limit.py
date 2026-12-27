from __future__ import annotations

from collections import deque
import threading
import time

from app.core.errors import AppError


class RateLimiter:
    """Rate limiter em memória (sliding window) por chave.

    Adequado para a fundação single-process; em produção multi-instância deve ser
    substituído/compartilhado (ex.: Redis/PostgreSQL) sem alterar a API do serviço.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def enforce(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        message: str = "Muitas tentativas. Tente novamente mais tarde.",
        code: str = "TOO_MANY_ATTEMPTS",
    ) -> None:
        if limit <= 0 or window_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            cutoff = now - window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
                raise AppError(
                    429,
                    code,
                    message,
                    headers={
                        "Retry-After": str(retry_after),
                        "X-RateLimit-Limit": str(limit),
                        "X-RateLimit-Remaining": "0",
                    },
                )
            bucket.append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)
