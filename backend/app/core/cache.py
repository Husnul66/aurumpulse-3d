from dataclasses import dataclass
from threading import RLock
from time import perf_counter
from typing import Generic, Literal, TypeVar

from cachetools import TTLCache


T = TypeVar("T")
CacheStatus = Literal["HIT", "MISS"]


@dataclass(frozen=True, slots=True)
class CacheTelemetry(Generic[T]):
    value: T | None
    cache_status: CacheStatus
    latency_ms: float


class TelemetryCache(Generic[T]):
    def __init__(self) -> None:
        self._cache: TTLCache[str, T] = TTLCache(maxsize=256, ttl=30)
        self._lock = RLock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> CacheTelemetry[T]:
        started_at = perf_counter()
        with self._lock:
            try:
                value = self._cache[key]
            except KeyError:
                value = None
                cache_status: CacheStatus = "MISS"
                self._misses += 1
            else:
                cache_status = "HIT"
                self._hits += 1

        return CacheTelemetry(
            value=value,
            cache_status=cache_status,
            latency_ms=(perf_counter() - started_at) * 1000,
        )

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "hits": self._hits,
                "misses": self._misses,
                "size": len(self._cache),
            }

    def set(self, key: str, value: T) -> CacheTelemetry[T]:
        started_at = perf_counter()
        with self._lock:
            cache_status: CacheStatus = "HIT" if key in self._cache else "MISS"
            self._cache[key] = value

        return CacheTelemetry(
            value=value,
            cache_status=cache_status,
            latency_ms=(perf_counter() - started_at) * 1000,
        )
