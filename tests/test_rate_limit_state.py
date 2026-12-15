from __future__ import annotations

import asyncio

from streamkeeper.core.rate_limit import AdaptiveRateLimiter, LimitRule


async def test_success_during_cooldown_does_not_reset_risk_level():
    limiter = AdaptiveRateLimiter()
    limiter.configure("ks", LimitRule(rate_per_second=100, burst=2, interval_ms=0, jitter_ms=0))
    cd = limiter.failure("ks", "byUser result=2", risk=True)
    assert cd > 0
    limiter.success("ks")  # 冷却期内其它接口成功
    # 冷却期结束后仍需保留风控等级，下一次风险失败应升级冷却
    state = limiter.export_state()
    assert state["ks"]["cooldown_level"] == 1
    cd2 = limiter.failure("ks", "again", risk=True)
    assert cd2 > cd


async def test_export_import_state_roundtrip():
    limiter = AdaptiveRateLimiter()
    limiter.configure("ks", LimitRule(rate_per_second=100, burst=2, interval_ms=0, jitter_ms=0))
    limiter.failure("ks", "limited", risk=True, retry_after=30.0)
    exported = limiter.export_state()
    assert exported["ks"]["cooldown_remaining_s"] > 0
    fresh = AdaptiveRateLimiter()
    fresh.configure("ks", LimitRule(rate_per_second=100, burst=2, interval_ms=0, jitter_ms=0))
    fresh.import_state(exported)
    assert fresh.snapshot()["ks"]["cooldown_remaining_s"] > 10
    assert fresh.snapshot()["ks"]["last_error"] == "limited"
    fresh.import_state({"unknown": {"cooldown_remaining_s": 99}})
    fresh.import_state(None)
