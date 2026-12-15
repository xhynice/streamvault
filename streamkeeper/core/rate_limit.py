from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from streamkeeper.core.errors import RateLimitExceeded, RiskControlError

logger = logging.getLogger(__name__)


class EventBus:
    """进程内事件总线：后台服务发事件，WebSocket 路由订阅后推给前端。"""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._history: deque[dict[str, Any]] = deque(maxlen=120)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def publish(self, event: str, **payload: Any) -> None:
        message = {"event": event, "ts": int(time.time() * 1000), **payload}
        self._history.append(message)
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(message)
                except Exception:
                    dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    def recent(self, limit: int = 30) -> list[dict[str, Any]]:
        return list(self._history)[-limit:]


@dataclass
class LimitRule:
    rate_per_second: float = 1.6
    burst: int = 2
    interval_ms: int = 420
    jitter_ms: int = 280
    max_consecutive_failures: int = 4


@dataclass
class _BucketState:
    tokens: float = 0.0
    updated: float = field(default_factory=time.monotonic)
    next_allowed: float = 0.0
    consecutive_failures: int = 0
    cooldown_until: float = 0.0
    cooldown_level: int = 0
    last_error: str = ""


class AdaptiveRateLimiter:
    """按平台维护的 token bucket + 自适应冷却。

    设计目标：
    - 正常时平滑节流并加入随机抖动，避免固定周期触发风控；
    - 连续失败或遇到 429 / 风控码时指数退避，冷却结束后用半开探测恢复；
    - 每个平台独立，下载 CDN 不占 API 配额。
    """

    def __init__(self) -> None:
        self.rules: dict[str, LimitRule] = {}
        self._states: dict[str, _BucketState] = defaultdict(_BucketState)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.metrics: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"allowed": 0, "throttled": 0, "risk_events": 0, "last_wait_ms": 0}
        )
        self._rng = __import__("random").Random()

    def configure(self, platform: str, rule: LimitRule) -> None:
        self.rules[platform] = rule
        st = self._states[platform]
        st.tokens = max(st.tokens, float(rule.burst))

    def export_state(self) -> dict[str, Any]:
        """导出可跨重启保存的冷却状态（剩余秒数，而非 monotonic 绝对值）。"""
        now = time.monotonic()
        out: dict[str, Any] = {}
        for platform in self.rules:
            st = self._states[platform]
            remaining = max(0.0, st.cooldown_until - now)
            if remaining > 0 or st.cooldown_level:
                out[platform] = {
                    "cooldown_remaining_s": round(remaining, 1),
                    "cooldown_level": int(st.cooldown_level),
                    "last_error": st.last_error[:200],
                }
        return out

    def import_state(self, data: dict[str, Any] | None) -> None:
        if not isinstance(data, dict):
            return
        now = time.monotonic()
        for platform, info in data.items():
            if platform not in self.rules or not isinstance(info, dict):
                continue
            st = self._states[platform]
            try:
                remaining = float(info.get("cooldown_remaining_s") or 0.0)
                st.cooldown_level = max(0, min(int(info.get("cooldown_level") or 0), 6))
                if remaining > 0:
                    st.cooldown_until = max(st.cooldown_until, now + min(remaining, 300.0))
                st.last_error = str(info.get("last_error") or "")[:200]
            except Exception:
                continue

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        out = {}
        for platform, rule in self.rules.items():
            st = self._states[platform]
            out[platform] = {
                "rate_per_second": rule.rate_per_second,
                "interval_ms": rule.interval_ms,
                "cooldown_remaining_s": round(max(0.0, st.cooldown_until - now), 2),
                "consecutive_failures": st.consecutive_failures,
                "last_error": st.last_error,
                **self.metrics[platform],
            }
        return out

    async def acquire(self, platform: str, *, priority: bool = False) -> float:
        rule = self.rules.get(platform) or LimitRule()
        st = self._states[platform]
        start = time.monotonic()
        while True:
            async with self._locks[platform]:
                now = time.monotonic()
                if st.cooldown_until > now:
                    wait = st.cooldown_until - now
                else:
                    # token refill
                    elapsed = max(0.0, now - st.updated)
                    st.tokens = min(float(rule.burst), st.tokens + elapsed * rule.rate_per_second)
                    st.updated = now
                    wait = max(0.0, st.next_allowed - now)
                    if wait <= 0 and (st.tokens >= 1 or st.cooldown_level > 0):
                        st.tokens = max(0.0, st.tokens - 1)
                        base = rule.interval_ms / 1000.0
                        jitter = (self._rng.randint(0, rule.jitter_ms) / 1000.0) if rule.jitter_ms else 0.0
                        st.next_allowed = now + base + jitter
                        self.metrics[platform]["allowed"] += 1
                        self.metrics[platform]["last_wait_ms"] = int((now - start) * 1000)
                        return (now - start) * 1000
                    if st.tokens < 1:
                        wait = max(wait, (1 - st.tokens) / max(rule.rate_per_second, 0.01))
            self.metrics[platform]["throttled"] += 1
            # 等待时释放锁，避免阻塞其它协程查看状态
            await asyncio.sleep(max(0.02, min(wait, 2.0)))

    def success(self, platform: str) -> None:
        st = self._states[platform]
        # 冷却期内其它接口的成功不能清空风控计数，否则会反复以最低冷却重试、加重上游风控
        if st.cooldown_until > time.monotonic():
            return
        st.consecutive_failures = 0
        st.cooldown_level = max(0, st.cooldown_level - 1)

    def failure(self, platform: str, error: str = "", *, risk: bool = False, retry_after: float | None = None) -> float:
        rule = self.rules.get(platform) or LimitRule()
        st = self._states[platform]
        st.consecutive_failures += 1
        st.last_error = error[:200]
        if risk or st.consecutive_failures >= rule.max_consecutive_failures:
            st.cooldown_level = min(st.cooldown_level + 1, 6)
            base = 2.0 if risk else 1.0
            cooldown = retry_after if retry_after else min(120.0, base * (2 ** (st.cooldown_level - 1)))
            st.cooldown_until = max(st.cooldown_until, time.monotonic() + cooldown)
            if risk:
                self.metrics[platform]["risk_events"] += 1
            logger.warning("平台 %s 进入冷却 %.1fs（连续失败 %s，risk=%s）：%s", platform, cooldown, st.consecutive_failures, risk, error)
            return cooldown
        return 0.0


class ConcurrencyGate:
    """平台级并发闸门，下载与 API 分开计数。"""

    def __init__(self, default_limit: int = 2) -> None:
        self.default_limit = default_limit
        self._limits: dict[str, int] = {}
        self._semaphores: dict[str, asyncio.Semaphore] = {}

    def configure(self, platform: str, limit: int) -> None:
        self._limits[platform] = max(1, int(limit))
        self._semaphores[platform] = asyncio.Semaphore(self._limits[platform])

    def semaphore(self, platform: str) -> asyncio.Semaphore:
        if platform not in self._semaphores:
            self.configure(platform, self.default_limit)
        return self._semaphores[platform]