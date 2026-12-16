"""运行时装配：规则热更新、平台注册表、任务引擎、下载器、直播、订阅、存储与调度。"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from streamkeeper.config import Settings
from streamkeeper.core.auth import AuthManager
from streamkeeper.core.errors import PlatformError, StreamKeeperError, UnsupportedUrlError
from streamkeeper.core.models import ResolvedTarget, host_allowed
from streamkeeper.core.rate_limit import AdaptiveRateLimiter, ConcurrencyGate, EventBus, LimitRule
from streamkeeper.db.database import Database, now_ts
from streamkeeper.platforms.kuaishou.adapter import KuaishouAdapter
from streamkeeper.platforms.douyin.adapter import DouyinAdapter
from streamkeeper.platforms.rules import RuleStore
from streamkeeper.services.collector import CollectService
from streamkeeper.services.downloader import ResumableDownloader
from streamkeeper.services.live import LiveManager
from streamkeeper.services.storage import StorageService
from streamkeeper.services.subscriptions import SubscriptionService
from streamkeeper.services.task_engine import TaskEngine

logger = logging.getLogger(__name__)

ADAPTER_CLASSES = {"douyin": DouyinAdapter, "kuaishou": KuaishouAdapter}


class PlatformRegistry:
    def __init__(self, rule_store: RuleStore) -> None:
        self.rule_store = rule_store
        self.adapters: dict[str, Any] = {}

    def register(self, adapter: Any) -> None:
        self.adapters[adapter.name] = adapter

    def get(self, platform: str) -> Any:
        adapter = self.adapters.get(platform)
        if adapter is None:
            raise UnsupportedUrlError(f"不支持的平台：{platform}")
        return adapter

    def rules_for(self, platform: str) -> dict[str, Any]:
        return self.get(platform).rules

    def list_platforms(self) -> list[dict[str, Any]]:
        out = []
        for name, adapter in self.adapters.items():
            rules = adapter.rules
            out.append({
                "name": name, "label": adapter.label, "version": rules.get("version"),
                "capabilities": adapter.capabilities(), "hosts": rules.get("hosts") or [],
                "notes": rules.get("notes") or "", "danmaku_note": rules.get("danmaku_note") or "",
            })
        return out

    async def resolve(self, url: str) -> ResolvedTarget:
        text = (url or "").strip()
        if not text:
            raise UnsupportedUrlError("请输入作品、账号或直播间链接")
        # 1) 直接匹配
        for adapter in self.adapters.values():
            target = adapter.match_url(text)
            if target:
                return target
        # 2) 短链/分享口令：按域名选择或逐个平台展开
        last_err: Exception | None = None
        candidates = list(self.adapters.values())
        host = ""
        try:
            from urllib.parse import urlparse
            host = (urlparse(text if text.startswith("http") else ("https://" + text.split()[0])).hostname or "").lower()
        except Exception:
            host = ""
        if host:
            ordered = []
            for adapter in candidates:
                allowed = adapter.rules.get("hosts") or []
                if host_allowed("https://" + host, allowed):
                    ordered.insert(0, adapter)
                else:
                    ordered.append(adapter)
            candidates = ordered
        for adapter in candidates:
            try:
                expanded = await adapter.expand_url(text)
                target = adapter.match_url(expanded)
                if target:
                    target.extra.setdefault("expanded_url", expanded)
                    return target
            except UnsupportedUrlError as exc:
                last_err = exc
                continue
            except StreamKeeperError as exc:
                last_err = exc
                continue
            except Exception as exc:
                last_err = exc
                continue
        raise UnsupportedUrlError(f"无法识别的链接：{text[:100]}") from last_err


@dataclass
class Runtime:
    settings: Settings
    db: Database | None = None
    auth: AuthManager | None = None
    bus: EventBus = field(default_factory=EventBus)
    limiter: AdaptiveRateLimiter = field(default_factory=AdaptiveRateLimiter)
    gate: ConcurrencyGate | None = None
    rules: RuleStore | None = None
    registry: PlatformRegistry | None = None
    downloader: ResumableDownloader | None = None
    collector: CollectService | None = None
    live: LiveManager | None = None
    subscriptions: SubscriptionService | None = None
    storage: StorageService | None = None
    engine: TaskEngine | None = None
    _scheduler_task: asyncio.Task | None = None
    _event_task: asyncio.Task | None = None
    _maintenance_task: asyncio.Task | None = None
    _stop: bool = False
    _last_remote_sync: float = 0.0
    _started_at: float = 0.0
    _last_watchdog: float = 0.0
    _last_runtime_status: float = 0.0
    _last_maintenance: dict[str, Any] = field(default_factory=dict)

    @classmethod
    async def create(cls, settings: Settings) -> "Runtime":
        rt = cls(settings=settings)
        rt._started_at = time.time()
        settings.ensure_dirs()
        rt.db = Database(settings.db_path)
        await rt.db.init()
        rt.auth = AuthManager(settings, rt.db)
        await rt.auth.init()
        rt.gate = ConcurrencyGate(settings.platform_concurrency)
        rt.rules = RuleStore(rt.db, bus=rt.bus)
        await rt.rules.init()
        rt.registry = PlatformRegistry(rt.rules)

        for platform, rule in rt.rules.all().items():
            cls_name = ADAPTER_CLASSES.get(platform)
            if not cls_name:
                continue
            adapter = cls_name(settings=settings, db=rt.db, limiter=rt.limiter, gate=rt.gate, bus=rt.bus, rules=rule)
            rt.registry.register(adapter)
            rt._apply_limits(platform, rule)
        rt.rules.on_change(rt._on_rule_change)
        try:
            rt.limiter.import_state(await rt.db.get_setting("ratelimit_state", {}))
        except Exception:
            pass

        rt.downloader = ResumableDownloader(settings=settings, db=rt.db, bus=rt.bus)
        rt.collector = CollectService(rt)
        rt.live = LiveManager(rt)
        rt.subscriptions = SubscriptionService(rt)
        rt.storage = StorageService(rt)
        rt.engine = TaskEngine(settings=settings, db=rt.db, bus=rt.bus)
        rt.engine.runtime = rt  # type: ignore[attr-defined]
        rt.engine.register("collect", rt.collector.run_collect_task)
        rt.engine.register("collect_comments", rt._run_collect_comments_task)
        rt.engine.register("live_record", rt.live.run_task)
        rt.engine.register("subscription_run", rt.subscriptions.run_task)
        rt.engine.register("storage_sync", rt.storage.run_task)

        await rt.downloader.start()
        rt._event_task = asyncio.create_task(rt._event_loop(), name="runtime-events")
        await rt.engine.start()
        await rt.live.start()
        rt._scheduler_task = asyncio.create_task(rt._scheduler_loop(), name="runtime-scheduler")
        rt._maintenance_task = asyncio.create_task(rt._maintenance_loop(), name="runtime-maintenance")
        logger.info("流藏 StreamVault 运行时已启动：adapters=%s data=%s", list(rt.registry.adapters), settings.data_dir)
        return rt

    async def close(self) -> None:
        self._stop = True
        for attr in ("_scheduler_task", "_event_task", "_maintenance_task"):
            t = getattr(self, attr)
            if t:
                t.cancel()
                with contextlib.suppress(Exception):
                    await t
                setattr(self, attr, None)
        if self.engine:
            await self.engine.close()
        # 优雅关闭时把正在录制的流按停止收尾（ffmpeg 收到 SIGINT 会写完当前分段）
        if self.live:
            await self.live.close()
        if self.downloader:
            await self.downloader.close()
        if self.registry:
            for adapter in self.registry.adapters.values():
                with contextlib.suppress(Exception):
                    await adapter.close()
        if self.db:
            await self.db.close()

    def _apply_limits(self, platform: str, rule: dict[str, Any]) -> None:
        limits = rule.get("limits") or {}
        interval_ms = max(100, int(limits.get("request_interval_ms") or 500))
        jitter_ms = max(0, int(limits.get("request_jitter_ms") or 0))
        rate = max(0.2, round(1000.0 / interval_ms, 2))
        burst = max(2, int(limits.get("max_concurrent_requests") or 1) + 1)
        self.limiter.configure(platform, LimitRule(rate_per_second=rate, burst=burst, interval_ms=interval_ms, jitter_ms=jitter_ms))
        if self.gate:
            self.gate.configure(platform, max(1, int(limits.get("max_concurrent_requests") or 1)))

    def _on_rule_change(self, platform: str, rule: dict[str, Any]) -> None:
        adapter = self.registry.adapters.get(platform) if self.registry else None
        if adapter and hasattr(adapter, "update_rules"):
            adapter.update_rules(rule)
        self._apply_limits(platform, rule)
        logger.info("平台规则已热更新：%s v%s", platform, rule.get("version"))

    async def _run_collect_comments_task(self, task: dict[str, Any]) -> dict[str, Any]:
        payload = task.get("payload") or {}
        platform = payload.get("platform") or task.get("platform") or ""
        work_id = str(payload.get("work_id") or "")
        if not platform or not work_id:
            # 也允许传作品链接
            target = await self.registry.resolve(str(payload.get("url") or ""))
            platform, work_id = target.platform, target.target_id
        opts = self.collector.options(payload.get("options"))
        result = await self.collector.collect_comments(platform, work_id, opts, task_id=int(task["id"]), enqueue_media=True)
        result.pop("_job_ids", None)
        await self.collector.export_work_metadata(platform, work_id)
        return result

    async def new_task(self, type_: str, title: str, *, platform: str = "", payload: dict[str, Any] | None = None,
                       priority: int = 5, parent_id: int | None = None, max_attempts: int = 3) -> int:
        task_id = await self.db.create_task(type_, title, platform=platform, payload=payload or {}, priority=priority,
                                            parent_id=parent_id, max_attempts=max_attempts)
        self.bus.publish("task.created", task_id=task_id, type=type_, title=title[:120], platform=platform)
        if self.engine:
            self.engine.wake()
        return task_id

    async def on_task_action(self, task: dict[str, Any], action: str) -> None:
        task_id = int(task["id"])
        if action in {"pause", "cancel"}:
            if self.downloader:
                await self.downloader.cancel_task_jobs(task_id, pause=(action == "pause"))
            # 如果该任务正在直播录制，停止对应会话
            if self.live and (action in {"cancel", "stop_live"} or action == "pause"):
                sessions = await self.db.list_live_sessions(active_only=True, limit=50)
                for s in sessions:
                    if s.get("task_id") and int(s["task_id"]) == task_id:
                        await self.live.stop_session(int(s["id"]), reason="任务已取消" if action == "cancel" else "任务已暂停",
                                                     status="stopped")
        elif action == "resume":
            if self.downloader:
                await self.downloader.resume_task_jobs(task_id)

    async def _event_loop(self) -> None:
        q = self.bus.subscribe()
        try:
            while not self._stop:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                try:
                    if event.get("event") == "download.completed" and self.storage:
                        await self.storage.auto_sync_completed(event)
                except Exception:
                    logger.exception("事件处理异常")
        except asyncio.CancelledError:
            return
        finally:
            self.bus.unsubscribe(q)

    async def _scheduler_loop(self) -> None:
        # 启动后先做一次订阅调度
        try:
            while not self._stop:
                try:
                    await self._scheduler_tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("调度器 tick 异常")
                await asyncio.sleep(max(3.0, float(getattr(self.settings, "scheduler_interval", 20.0))))
        except asyncio.CancelledError:
            return

    async def _scheduler_tick(self) -> None:
        now = time.time()
        # 0) 任务看门狗与运行时心跳（每 60s/30s 一次，轻量）
        if now - self._last_watchdog >= 60 or self._last_watchdog == 0.0:
            self._last_watchdog = now
            try:
                recovered = await self.engine.recover_stale_tasks()
                if recovered:
                    logger.warning("任务看门狗回收了 %s 个心跳超时任务", recovered)
            except Exception as exc:
                logger.warning("任务看门狗异常：%s", exc)
        if now - self._last_runtime_status >= 30 or self._last_runtime_status == 0.0:
            self._last_runtime_status = now
            try:
                await self.db.set_setting("runtime_status", {
                    "started_at": int(self._started_at), "heartbeat_at": int(now),
                    "uptime_seconds": int(now - self._started_at),
                    "active_live_sessions": len(getattr(self.live, "_runners", {}) or {}),
                    "last_maintenance": self._last_maintenance,
                })
                await self.db.set_setting("ratelimit_state", self.limiter.export_state())
            except Exception:
                pass
        # 1) 到期订阅 → subscription_run 任务（避免重复排队）
        due = await self.db.list_due_subscriptions()
        if due:
            active = await self.db.list_tasks(status="active", type_="subscription_run", limit=50)
            pending_ids: set[int] = set()
            for t in active:
                try:
                    sid = int((t.get("payload") or {}).get("subscription_id") or 0)
                    if sid:
                        pending_ids.add(sid)
                except Exception:
                    pass
            for sub in due:
                sid = int(sub["id"])
                if sid in pending_ids:
                    continue
                await self.new_task("subscription_run", f"订阅检查 · {sub.get('account_name') or sub['account_key']}",
                                    platform=sub["platform"], payload={"subscription_id": sid, "trigger": "schedule"}, priority=4)
                pending_ids.add(sid)
        # 2) 远端规则定期同步
        url = getattr(self.settings, "rules_sync_url", None)
        if url and time.time() - self._last_remote_sync > 1800:
            self._last_remote_sync = time.time()
            try:
                await self.rules.sync_remote(url)
            except Exception as exc:
                logger.warning("远端规则同步失败：%s", exc)

    async def _maintenance_loop(self) -> None:
        interval = max(30.0, float(getattr(self.settings, "maintenance_interval", 3600.0) or 3600.0))
        try:
            await asyncio.sleep(min(60.0, interval))
            while not self._stop:
                try:
                    await self._maintenance_tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("维护任务异常")
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return

    async def _maintenance_tick(self) -> dict[str, Any]:
        retention = int(getattr(self.settings, "task_log_retention_days", 30) or 30)
        pruned_logs = await self.db.prune_task_logs(retention)
        pruned_events = await self.db.prune_monitor_events(200)
        pruned_cp = await self.db.prune_collect_checkpoints(14)
        await self.db.optimize()
        # 清理残留的 .tmp 导出文件（超过 1 天的）
        tmp_removed = 0
        try:
            cutoff = time.time() - 86400
            for folder in (self.settings.metadata_dir, self.settings.exports_dir):
                if folder.exists():
                    for path in folder.rglob("*.tmp"):
                        try:
                            if path.stat().st_mtime < cutoff:
                                path.unlink(missing_ok=True)
                                tmp_removed += 1
                        except OSError:
                            pass
        except Exception:
            pass
        self._last_maintenance = {
            "at": int(time.time()), "task_logs_pruned": pruned_logs, "monitor_events_pruned": pruned_events,
            "checkpoints_pruned": pruned_cp, "tmp_files_removed": tmp_removed,
        }
        logger.info("运行时维护完成：%s", self._last_maintenance)
        return self._last_maintenance

    async def system_status(self) -> dict[str, Any]:
        import os
        import resource
        import shutil
        now = time.time()
        disk = {}
        try:
            usage = shutil.disk_usage(self.settings.data_dir)
            disk = {"total_bytes": usage.total, "used_bytes": usage.used, "free_bytes": usage.free,
                    "used_percent": round(usage.used / usage.total * 100, 1) if usage.total else 0}
        except Exception:
            pass
        db_path = self.settings.db_path
        db_bytes = db_path.stat().st_size if db_path.exists() else 0
        wal_path = Path(str(db_path) + "-wal")
        wal_bytes = wal_path.stat().st_size if wal_path.exists() else 0
        counts = await self.db.fetchone(
            "SELECT "
            "SUM(CASE WHEN status='running' THEN 1 ELSE 0 END) AS running, "
            "SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending, "
            "SUM(CASE WHEN status='paused' THEN 1 ELSE 0 END) AS paused, "
            "SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed, "
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS completed FROM tasks"
        ) or {}
        live_active = int(await self.db.scalar(
            "SELECT COUNT(*) FROM live_sessions WHERE status IN ('starting','live','reconnecting')", default=0))
        return {
            "version": "1.0.0", "started_at": int(self._started_at),
            "uptime_seconds": int(now - self._started_at) if self._started_at else 0,
            "now": int(now), "pid": os.getpid(),
            "memory_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1),
            "disk": disk, "db_bytes": db_bytes, "db_wal_bytes": wal_bytes,
            "tasks": {k: int(counts.get(k) or 0) for k in ("running", "pending", "paused", "failed", "completed")},
            "active_live_sessions": live_active,
            "active_downloads": len(getattr(self.downloader, "_active", {}) or {}) if self.downloader else 0,
            "rate_limit": self.limiter.snapshot(),
            "response_cache": {name: getattr(getattr(a, "client", None), "_cache", None).stats()
                               for name, a in (self.registry.adapters.items() if self.registry else [])
                               if getattr(getattr(a, "client", None), "_cache", None) is not None},
            "last_watchdog_at": int(self._last_watchdog or 0),
            "last_maintenance": self._last_maintenance,
            "maintenance_interval_s": float(getattr(self.settings, "maintenance_interval", 3600.0) or 3600.0),
            "task_stale_seconds": int(getattr(self.settings, "task_stale_seconds", 7200) or 0),
        }

    # ------------------------------------------------------------------ 身份 Cookie 管理
    @staticmethod
    def _parse_cookie_header(raw: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for part in (raw or "").replace("\n", ";").split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            k = k.strip()
            if k and k not in {"Path", "Domain", "Expires", "Max-Age", "SameSite", "Secure", "HttpOnly"}:
                out[k] = v.strip()
        return out

    async def save_login_cookie(self, platform: str, raw_cookie: str, label: str = "登录态 Cookie") -> dict[str, Any]:
        if platform not in (self.registry.adapters if self.registry else {}):
            raise PlatformError(f"不支持的平台：{platform}")
        cookies = self._parse_cookie_header(raw_cookie)
        if len(cookies) < 1 or (not any(k in cookies for k in ("sessionid", "sessionid_ss", "passToken", "sid", "userId", "kuaishou.web.cp.api_st", "kuaishou.web.cp.api_ph"))):
            if len(cookies) < 2:
                raise PlatformError("Cookie 格式无效，请粘贴完整的 Cookie 字符串（key=value; ...）", code="BAD_COOKIE")
        device = {"source": "manual", "created_at": int(time.time()), "ua": "manual"}
        await self.db.save_identity(platform, "login", cookies, device, label=label, status="active")
        adapter = self.registry.adapters.get(platform)
        if adapter and hasattr(adapter, "client") and hasattr(adapter.client, "clear_login_cache"):
            adapter.client.clear_login_cache()
        self.bus.publish("identity.updated", platform=platform, kind="login")
        return await self.identity_summary(platform, "login")

    async def identity_summary(self, platform: str, kind: str) -> dict[str, Any]:
        row = await self.db.get_identity(platform, kind) or {}
        cookies = row.get("cookies") or {}
        device = row.get("device") or {}
        return {
            "platform": platform, "kind": kind, "exists": bool(row), "label": row.get("label") or "",
            "status": row.get("status") or "missing", "cookie_names": sorted(cookies.keys()),
            "cookie_count": len(cookies), "device": {
                "webid": (str(device.get("webid") or "")[:4] + "…" + str(device.get("webid") or "")[-4:]) if device.get("webid") else "",
                "verified": bool(device.get("verified")), "source": device.get("source") or "", "created_at": device.get("created_at") or 0,
                "verified_at": device.get("verified_at") or 0, "uifid_len": len(str(device.get("uifid") or "")),
            },
            "last_used_at": row.get("last_used_at") or 0, "use_count": row.get("use_count") or 0,
            "last_error": row.get("last_error") or "", "cooldown_until": row.get("cooldown_until") or 0,
            "updated_at": row.get("updated_at") or 0,
        }

    async def list_identities(self) -> list[dict[str, Any]]:
        rows = await self.db.list_identities()
        out = []
        for r in rows:
            item = await self.identity_summary(r["platform"], r["kind"])
            out.append(item)
        return out

    async def set_manual_guest_cookie(self, platform: str, raw: str) -> dict[str, Any]:
        cookies = self._parse_cookie_header(raw)
        if platform == "douyin":
            if not (cookies.get("ttwid") and ("UIFID_TEMP" in cookies or "UIFID" in cookies)):
                raise PlatformError("抖音游客 Cookie 至少需要 ttwid 与 UIFID_TEMP（页面 JS 生成的游客指纹）", code="BAD_COOKIE")
            await self.db.set_setting("douyin_guest_cookie", raw.strip())
            await self.db.execute("UPDATE platform_identities SET status='stale' WHERE platform='douyin' AND kind='guest'")
            adapter = self.registry.adapters.get("douyin")
            if adapter:
                adapter.client._guest = None
            return {"ok": True, "mode": "manual_guest", "cookie_count": len(cookies)}
        raise PlatformError("仅抖音支持手动游客 Cookie；快手游客身份自动用 did 生成", code="BAD_COOKIE")