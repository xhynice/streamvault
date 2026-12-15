from __future__ import annotations

import asyncio
import time

from streamkeeper.core.rate_limit import AdaptiveRateLimiter, ConcurrencyGate, EventBus, LimitRule


async def test_token_bucket_burst_and_throttle():
    limiter = AdaptiveRateLimiter()
    limiter.configure("unit", LimitRule(rate_per_second=100, burst=2, interval_ms=0, jitter_ms=0))
    t0 = time.monotonic()
    await asyncio.gather(*(limiter.acquire("unit") for _ in range(4)))
    elapsed = time.monotonic() - t0
    snap = limiter.snapshot()["unit"]
    assert snap["allowed"] == 4 and snap["throttled"] >= 1
    assert elapsed >= 0.02


async def test_risk_failure_enters_cooldown_and_success_recovers():
    limiter = AdaptiveRateLimiter()
    limiter.configure("unit", LimitRule(rate_per_second=50, burst=2, interval_ms=0, jitter_ms=0, max_consecutive_failures=3))
    limiter.failure("unit", "http 429", risk=True, retry_after=0.08)
    snap = limiter.snapshot()["unit"]
    assert snap["risk_events"] == 1 and snap["cooldown_remaining_s"] > 0
    t0 = time.monotonic()
    await limiter.acquire("unit")
    assert time.monotonic() - t0 >= 0.06
    limiter.success("unit")
    assert limiter.snapshot()["unit"]["consecutive_failures"] == 0
    for _ in range(3):
        limiter.failure("unit", "network reset", retry_after=0.05)
    assert limiter.snapshot()["unit"]["cooldown_remaining_s"] > 0


def test_event_bus_history_and_gate_limits():
    bus = EventBus()
    q = bus.subscribe()
    for i in range(5):
        bus.publish("progress", i=i)
    assert q.qsize() == 5 and q.get_nowait()["i"] == 0
    assert len(bus.recent(3)) == 3 and bus.recent(3)[-1]["i"] == 4
    gate = ConcurrencyGate(default_limit=2)
    assert gate.semaphore("x") is gate.semaphore("x")
    gate.configure("x", 1)
    assert gate.semaphore("x") is not gate.semaphore("y")
