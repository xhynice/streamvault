"""持久化后台任务引擎：并发调度、重试、暂停/恢复/取消与优雅关闭。"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

from streamkeeper.core.errors import StreamKeeperError
from streamkeeper.db.database import now_ts

logger = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class TaskEngine:
    def __init__(self, *, settings: Any, db: Any, bus: Any) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.handlers: dict[str, Handler] = {}
        self._loop_task: asyncio.Task | None = None
        self._active: dict[int, asyncio.Task] = {}
        self._active_types: dict[int, str] = {}
        self._wake = asyncio.Event()
        self._stop = False

    def register(self, type_: str, handler: Handler) -> None:
        self.handlers[type_] = handler

    def wake(self) -> None:
        self._wake.set()

    async def start(self) -> None:
        self._stop = False
        await self.db.recover_tasks()
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._dispatch_loop(), name="task-engine")
        self.wake()

    async def close(self) -> None:
        self._stop = True
        self._wake.set()
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except (asyncio.CancelledError, Exception):
                pass
            self._loop_task = None
        active = list(self._active.items())
        for task_id, t in active:
            t.cancel()
        if active:
            await asyncio.gather(*[t for _, t in active], return_exceptions=True)
        # 优雅关闭时，被中断的普通任务回到 pending 等待重启恢复；下载任务由 Downloader 暂停保存 .part
        for task_id, _ in active:
            cur = await self.db.get_task(task_id)
            if cur and cur["status"] == "running":
                await self.db.update_task(task_id, status="pending", error="服务关闭，任务将在重启后自动续跑", progress=0, scheduled_at=0)
        self._active.clear()
        self._active_types.clear()

    async def _dispatch_loop(self) -> None:
        max_short = max(1, int(getattr(self.settings, "max_workers", 3)))
        while not self._stop:
            try:
                self._wake.clear()
                for tid, t in list(self._active.items()):
                    if t.done():
                        self._active.pop(tid, None)
                        self._active_types.pop(tid, None)
                live_active = sum(1 for t in self._active_types.values() if t == "live_record")
                short_active = len(self._active) - live_active
                tasks = await self.db.list_runnable_tasks(limit=12)
                claimed_any = False
                for task in tasks:
                    if self._stop:
                        break
                    typ = task.get("type") or ""
                    if typ != "live_record" and short_active >= max_short:
                        continue
                    tid = int(task["id"])
                    if tid in self._active:
                        continue
                    if await self.db.claim_task(tid):
                        claimed_any = True
                        if typ != "live_record":
                            short_active += 1
                        runner = asyncio.create_task(self._run_claimed(task), name=f"task-{tid}-{typ}")
                        self._active[tid] = runner
                        self._active_types[tid] = typ
                        if typ == "live_record":
                            live_active += 1
                if not claimed_any:
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=0.4)
                    except asyncio.TimeoutError:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("任务调度循环异常")
                await asyncio.sleep(1.0)

    async def _run_claimed(self, task: dict[str, Any]) -> None:
        task_id = int(task["id"])
        typ = task.get("type") or ""
        attempts = int(task.get("attempts") or 0) + 1
        started = now_ts()
        await self.db.update_task(task_id, attempts=attempts, started_at=started, heartbeat_at=started, progress=1, error="")
        await self.db.add_task_log(task_id, f"任务开始（第 {attempts} 次尝试）")
        self.bus.publish("task.started", task_id=task_id, type=typ, platform=task.get("platform") or "", title=task.get("title") or "",
                         attempts=attempts)
        handler = self.handlers.get(typ)
        try:
            if handler is None:
                raise StreamKeeperError(f"未知任务类型：{typ}", code="UNKNOWN_TASK_TYPE")
            result = await handler(task)
            cur = await self.db.get_task(task_id)
            if cur and cur["status"] == "running":
                await self.db.update_task(task_id, status="completed", progress=100, result=result or {},
                                          finished_at=now_ts(), heartbeat_at=now_ts(), error="")
                await self.db.add_task_log(task_id, "任务完成")
                self.bus.publish("task.finished", task_id=task_id, type=typ, status="completed", title=task.get("title") or "",
                                 platform=task.get("platform") or "", result_brief=self._brief(result))
            else:
                await self.db.add_task_log(task_id, f"任务处理器结束，当前状态：{cur['status'] if cur else 'unknown'}")
        except asyncio.CancelledError:
            cur = await self.db.get_task(task_id)
            if cur and cur["status"] not in {"paused", "cancelled"}:
                await self.db.update_task(task_id, status="cancelled", finished_at=now_ts(), error="任务已取消")
                self.bus.publish("task.finished", task_id=task_id, type=typ, status="cancelled", title=task.get("title") or "",
                                 platform=task.get("platform") or "")
            raise
        except Exception as exc:
            cur = await self.db.get_task(task_id)
            if cur and cur["status"] in {"paused", "cancelled"}:
                await self.db.add_task_log(task_id, f"任务已停止（{cur['status']}）", level="warn")
                return
            message = getattr(exc, "message", None) or str(exc) or exc.__class__.__name__
            retryable = bool(getattr(exc, "retryable", False)) and not isinstance(exc, StreamKeeperError) or (
                isinstance(exc, StreamKeeperError) and bool(getattr(exc, "retryable", False))
            )
            max_attempts = int(task.get("max_attempts") or 3)
            result_payload = None
            detail = getattr(exc, "detail", None)
            if isinstance(detail, dict) and "result" in detail:
                result_payload = detail.get("result")
            await self.db.add_task_log(task_id, f"任务失败：{message}", level="error")
            if retryable and attempts < max_attempts:
                delay = min(60, 5 * (2 ** (attempts - 1)))
                await self.db.update_task(task_id, status="pending", error=f"失败将重试（{attempts}/{max_attempts}）：{message}"[:400],
                                          scheduled_at=now_ts() + delay, progress=0, heartbeat_at=now_ts(),
                                          **({"result": result_payload} if result_payload is not None else {}))
                await self.db.add_task_log(task_id, f"{delay}s 后自动重试", level="warn")
                self.bus.publish("task.retry", task_id=task_id, type=typ, error=message[:200], delay_s=delay)
            else:
                fields: dict[str, Any] = {"status": "failed", "error": message[:600], "finished_at": now_ts()}
                if result_payload is not None:
                    fields["result"] = result_payload
                await self.db.update_task(task_id, **fields)
                self.bus.publish("task.finished", task_id=task_id, type=typ, status="failed", title=task.get("title") or "",
                                 platform=task.get("platform") or "", error=message[:200])
        except BaseException as exc:
            logger.exception("任务 %s 未知异常：%s", task_id, exc)
            cur = await self.db.get_task(task_id)
            if cur and cur["status"] == "running":
                await self.db.update_task(task_id, status="failed", error=f"未知异常：{exc}"[:400], finished_at=now_ts())
                self.bus.publish("task.finished", task_id=task_id, type=typ, status="failed", title=task.get("title") or "")

    @staticmethod
    def _brief(result: Any) -> str:
        if not isinstance(result, dict):
            return ""
        for k in ("work_id", "session_id", "subscription_id"):
            if k in result:
                return f"{k}={result[k]}"
        return ""

    async def recover_stale_tasks(self) -> int:
        """长时间运行看门狗：强制回收心跳超时的非直播任务，避免槽位被僵尸任务占满。"""
        threshold = int(getattr(self.settings, "task_stale_seconds", 7200) or 0)
        if threshold <= 0:
            return 0
        now = now_ts()
        rows = await self.db.list_tasks(status="running", limit=200)
        recovered = 0
        for t in rows:
            if t.get("type") == "live_record":
                continue
            hb = int(t.get("heartbeat_at") or t.get("started_at") or 0)
            if hb and now - hb < threshold:
                continue
            tid = int(t["id"])
            cur = await self.db.get_task(tid)
            if not cur or cur["status"] != "running":
                continue
            attempts = int(cur.get("attempts") or 0)
            max_attempts = int(cur.get("max_attempts") or 3)
            message = f"任务超过 {threshold}s 无心跳，已由看门狗中断"
            runner = self._active.get(tid)
            if runner and not runner.done():
                await self.db.add_task_log(tid, message + "，正在取消旧协程", level="warn")
                runner.cancel()
                try:
                    await asyncio.wait_for(asyncio.gather(runner, return_exceptions=True), timeout=5.0)
                except Exception:
                    pass
                self._active.pop(tid, None)
                self._active_types.pop(tid, None)
            cur = await self.db.get_task(tid)
            if not cur or cur["status"] != "running":
                # 旧协程可能已把状态写成 cancelled
                if cur and cur["status"] == "cancelled" and attempts < max_attempts:
                    await self.db.update_task(tid, status="pending", scheduled_at=now + 10, progress=0,
                                              heartbeat_at=now, error=message + "，将自动重试")
                    await self.db.add_task_log(tid, f"{message}；10s 后自动重试（{attempts}/{max_attempts}）", level="warn")
                    self.bus.publish("task.retry", task_id=tid, type=t.get("type") or "", error=message, delay_s=10)
                    recovered += 1
                continue
            await self.db.add_task_log(tid, message, level="error")
            if attempts < max_attempts:
                await self.db.update_task(tid, status="pending", scheduled_at=now + 10, progress=0,
                                          heartbeat_at=now, error=message + "，将自动重试")
                self.bus.publish("task.retry", task_id=tid, type=t.get("type") or "", error=message, delay_s=10)
            else:
                await self.db.update_task(tid, status="failed", finished_at=now, error=message + "，已达最大重试次数")
                self.bus.publish("task.finished", task_id=tid, type=t.get("type") or "", status="failed",
                                 title=cur.get("title") or "", error=message)
            recovered += 1
        if recovered:
            self.wake()
        return recovered

    async def request_action(self, task_id: int, action: str) -> dict[str, Any] | None:
        task = await self.db.get_task(task_id)
        if not task:
            return None
        if action not in {"pause", "resume", "cancel", "retry"}:
            raise StreamKeeperError("不支持的任务操作", code="BAD_ACTION")
        if action in {"pause", "cancel"} and task["status"] not in {"pending", "running"}:
            return task
        if action == "resume" and task["status"] != "paused":
            return task
        if action == "retry" and task["status"] not in {"failed", "cancelled"}:
            return task
        updated = await self.db.request_task_action(task_id, action)
        runtime = getattr(self, "runtime", None)
        if runtime is not None:
            await runtime.on_task_action(task, action)
        runner = self._active.get(task_id)
        if action in {"pause", "cancel"} and runner and not runner.done():
            # 给 live 任务走 stop_session 的优雅路径；其他任务直接取消协程
            if task.get("type") == "live_record":
                if runtime is not None:
                    await runtime.on_task_action(task, "stop_live" if action == "cancel" else "stop_live")
                if runner and not runner.done():
                    runner.cancel()
            else:
                runner.cancel()
        if action in {"resume", "retry"}:
            self.wake()
        return await self.db.get_task(task_id)