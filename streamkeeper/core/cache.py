"""轻量进程内 TTL 缓存 + 单飞（single-flight）合并。

用途：
- 同一作品/用户/直播页在订阅、批量采集、重复解析时短时间内只向上游请求一次；
- 多个任务同时解析同一链接时只发起一个上游请求，其余等待同一结果；
- 只缓存 SSR 页面与短链展开结果，评论/直播流/签名参数不缓存，避免数据陈旧或风险。
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable


class AsyncTTLCache:
    def __init__(self, *, maxsize: int = 512) -> None:
        self.maxsize = max(16, int(maxsize))
        self._data: dict[str, tuple[float, Any]] = {}
        self._inflight: dict[str, asyncio.Future[Any]] = {}
        self._lock = asyncio.Lock()
        self.hits = 0
        self.misses = 0
        self.coalesced = 0

    def _purge(self, now: float) -> None:
        if len(self._data) <= self.maxsize:
            return
        for key in [k for k, (exp, _) in self._data.items() if exp <= now]:
            self._data.pop(key, None)
        while len(self._data) > self.maxsize:
            oldest = min(self._data.items(), key=lambda kv: kv[1][0])[0]
            self._data.pop(oldest, None)

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if not item:
            return None
        exp, value = item
        if exp <= time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        if ttl <= 0:
            return
        now = time.monotonic()
        self._data[key] = (now + ttl, value)
        self._purge(now)

    def invalidate(self, prefix: str = "") -> None:
        if not prefix:
            self._data.clear()
            return
        for key in [k for k in self._data if k.startswith(prefix)]:
            self._data.pop(key, None)

    async def get_or_load(self, key: str, ttl: float, loader: Callable[[], Awaitable[Any]]) -> Any:
        cached = self.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        loop = asyncio.get_running_loop()
        async with self._lock:
            cached = self.get(key)
            if cached is not None:
                self.hits += 1
                return cached
            fut = self._inflight.get(key)
            owner = fut is None
            if owner:
                fut = loop.create_future()
                self._inflight[key] = fut
        if not owner:
            self.coalesced += 1
            return await asyncio.shield(fut)
        self.misses += 1
        try:
            value = await loader()
        except BaseException as exc:
            async with self._lock:
                self._inflight.pop(key, None)
            if not fut.done():
                fut.set_exception(exc)
                # 避免未消费异常告警
                fut.exception()
            raise
        self.set(key, value, ttl)
        async with self._lock:
            self._inflight.pop(key, None)
        if not fut.done():
            fut.set_result(value)
        return value

    def stats(self) -> dict[str, int]:
        now = time.monotonic()
        return {
            "entries": sum(1 for exp, _ in self._data.values() if exp > now),
            "hits": self.hits, "misses": self.misses, "coalesced": self.coalesced,
        }