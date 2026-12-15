from __future__ import annotations

import asyncio

from streamkeeper.core.cache import AsyncTTLCache


async def test_ttl_cache_hit_expire_and_single_flight():
    cache = AsyncTTLCache(maxsize=32)
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return {"v": calls}

    results = await asyncio.gather(*(cache.get_or_load("same", 1.0, loader) for _ in range(8)))
    assert calls == 1
    assert all(r == {"v": 1} for r in results)
    stats = cache.stats()
    assert stats["entries"] == 1 and stats["coalesced"] == 7
    # 命中缓存
    assert await cache.get_or_load("same", 1.0, loader) == {"v": 1}
    assert calls == 1
    # 过期后重新加载
    cache.set("short", "x", 0.01)
    await asyncio.sleep(0.03)
    assert cache.get("short") is None
    cache.invalidate("same")
    assert cache.get("same") is None


async def test_single_flight_propagates_error_and_cleans_up():
    cache = AsyncTTLCache(maxsize=8)
    calls = 0

    async def bad():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        raise RuntimeError("upstream down")

    out = await asyncio.gather(*(cache.get_or_load("k", 1.0, bad) for _ in range(3)), return_exceptions=True)
    assert calls == 1
    assert all(isinstance(x, RuntimeError) for x in out)
    # 失败后可重试
    assert await cache.get_or_load("k", 1.0, lambda: asyncio.sleep(0, result="ok")) == "ok"
