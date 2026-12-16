"""直播间录制与弹幕采集管理：ffmpeg 分段录制、断线/卡顿/下播恢复、弹幕游标续接。"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import shutil
import signal
import time
from collections import deque
from pathlib import Path
from typing import Any

from streamkeeper.core.errors import NeedCaptchaError, OfflineError, PlatformError, RiskControlError, StreamKeeperError
from streamkeeper.core.models import author_dir_name, safe_filename
from streamkeeper.db.database import now_ts
from streamkeeper.platforms.kuaishou.parser import DESKTOP_UA
from streamkeeper.platforms.douyin.signer import PROFILE_UA

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = {"starting", "live", "reconnecting"}


class LiveManager:
    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.settings = runtime.settings
        self.db = runtime.db
        self.bus = runtime.bus
        self._runners: dict[int, asyncio.Task] = {}
        self._stop_events: dict[int, asyncio.Event] = {}
        self._results: dict[int, dict[str, Any]] = {}

    async def start(self) -> None:
        await self.recover_sessions()

    async def close(self) -> None:
        for sid, ev in list(self._stop_events.items()):
            ev.set()
        tasks = list(self._runners.values())
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._runners.clear()

    def _publish(self, event: str, **payload: Any) -> None:
        self.bus.publish(event, **payload)

    async def _log(self, session_id: int, message: str, *, level: str = "info", task_id: int | None = None) -> None:
        if task_id:
            await self.db.add_task_log(task_id, f"[直播 {session_id}] {message}", level=level)
        self._publish("live.log", session_id=session_id, task_id=task_id, level=level, message=message)

    # ------------------------------------------------------------------ 创建/恢复
    def _rules(self, platform: str) -> dict[str, Any]:
        return self.rt.registry.rules_for(platform)

    def _grace_seconds(self, platform: str) -> float:
        limits = self._rules(platform).get("limits") or {}
        return float(limits.get("live_offline_grace_s") or 25.0)

    def _poll_interval(self, platform: str) -> float:
        limits = self._rules(platform).get("limits") or {}
        return max(0.6, float(limits.get("live_poll_interval_s") or 2.0))

    def record_dir_for(self, platform: str, room_key: str, session_name: str, room: Any) -> Path:
        """直播归档目录：平台/作者（昵称_稳定ID）/直播间稳定标识/会话目录。"""
        anchor_id = str(getattr(room, "anchor_id", "") or getattr(room, "room_id", "") or room_key or "unknown")
        anchor_name = str(getattr(room, "anchor_name", "") or getattr(room, "title", "") or room_key or "unknown")
        author_dir = author_dir_name(author_id=anchor_id, author_name=anchor_name)
        room_dir = safe_filename(str(room_key), fallback="room", max_len=80)
        return (self.settings.recordings_dir / safe_filename(platform, fallback="platform", max_len=32)
                / author_dir / room_dir / session_name)

    async def _ensure_session_record_dir(self, session: dict[str, Any], room: Any, record_dir: Path | None) -> Path:
        """拿到真实主播资料后确定会话目录；空目录迁到作者分层，含文件的历史目录保持原样兼容。"""
        platform = str(session.get("platform") or "")
        room_key = str(session.get("room_key") or "")
        if record_dir is not None and str(record_dir) not in {"", "."}:
            session_name = record_dir.name
        else:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            session_name = f"{stamp}_{int(time.time() * 1000) % 100000}"
        desired = self.record_dir_for(platform, room_key, session_name, room)
        if record_dir is not None and str(record_dir) not in {"", "."} and record_dir.exists() and record_dir.resolve() != desired.resolve():
            try:
                has_files = any(p.is_file() for p in record_dir.rglob("*"))
            except OSError:
                has_files = True
            if has_files:
                return record_dir
            shutil.rmtree(record_dir, ignore_errors=True)
        desired.mkdir(parents=True, exist_ok=True)
        if str(session.get("record_dir") or "") != str(desired):
            await self.db.update_live_session(int(session["id"]), record_dir=str(desired))
            session["record_dir"] = str(desired)
        return desired

    async def create_session(
        self, *, platform: str, room_key: str, task_id: int | None = None, quality: str = "best",
        record_enabled: bool = True, danmaku_enabled: bool = True, danmaku_categories: list[str] | None = None,
        options: dict[str, Any] | None = None,
    ) -> int:
        # 会话目录在首次拿到真实主播昵称/稳定 ID 后按「平台/作者/直播间/会话」创建，避免产生平铺空目录
        session_id = await self.db.create_live_session({
            "task_id": task_id, "platform": platform, "room_key": str(room_key), "status": "starting",
            "quality_requested": quality or "best", "record_enabled": record_enabled,
            "danmaku_enabled": danmaku_enabled, "danmaku_categories": danmaku_categories or [],
            "record_dir": "", "options": options or {},
        })
        self._publish("live.session", session_id=session_id, platform=platform, room_key=str(room_key), status="starting")
        return session_id

    async def spawn(self, session_id: int) -> asyncio.Task:
        old = self._runners.get(session_id)
        if old and not old.done():
            return old
        self._stop_events[session_id] = asyncio.Event()
        task = asyncio.create_task(self._run_session(session_id), name=f"live-session-{session_id}")
        self._runners[session_id] = task

        def _cleanup(t: asyncio.Task) -> None:
            self._runners.pop(session_id, None)
            if t.cancelled():
                return
            exc = t.exception()
            if exc:
                logger.error("直播会话 %s 异常退出：%s", session_id, exc)

        task.add_done_callback(_cleanup)
        return task

    async def recover_sessions(self) -> None:
        sessions = await self.db.list_live_sessions(active_only=True, limit=20)
        for s in sessions:
            sid = int(s["id"])
            if sid in self._runners:
                continue
            if s.get("task_id"):
                await self.db.update_task(int(s["task_id"]), status="running", error="服务重启后自动恢复直播任务")
            await self.db.update_live_session(sid, status="reconnecting", error="服务重启，正在恢复录制")
            await self.spawn(sid)

    async def start_and_spawn(self, **kwargs: Any) -> int:
        sid = await self.create_session(**kwargs)
        await self.spawn(sid)
        return sid

    async def run_task(self, task: dict[str, Any]) -> dict[str, Any]:
        """TaskEngine 的 live_record 处理器：创建会话并等待直播结束。"""
        payload = task.get("payload") or {}
        platform = payload.get("platform") or task.get("platform") or ""
        room_key = str(payload.get("room_key") or "")
        if not platform or not room_key:
            # 允许直接传直播间 URL
            url = payload.get("url") or ""
            if url:
                target = await self.rt.registry.resolve(url)
                if target.kind != "live":
                    raise PlatformError("该链接不是直播间链接")
                platform, room_key = target.platform, target.target_id
            else:
                raise PlatformError("直播任务缺少平台或直播间标识")
        sid = await self.create_session(
            platform=platform, room_key=room_key, task_id=int(task["id"]),
            quality=str(payload.get("quality") or "best"),
            record_enabled=bool(payload.get("record", True)),
            danmaku_enabled=bool(payload.get("danmaku", True)),
            danmaku_categories=list(payload.get("danmaku_categories") or []),
            options=dict(payload.get("options") or {}),
        )
        task_obj = await self.spawn(sid)
        self._results.pop(sid, None)
        try:
            return await task_obj
        except asyncio.CancelledError:
            await self.stop_session(sid, reason="任务被取消")
            raise

    async def run_from_collect_task(self, task: dict[str, Any], target: Any) -> dict[str, Any]:
        payload = task.get("payload") or {}
        options = payload.get("options") or {}
        new_task_payload = {
            "platform": target.platform, "room_key": target.target_id,
            "quality": options.get("quality") or payload.get("quality") or "best",
            "record": options.get("record", True), "danmaku": options.get("danmaku", True),
            "danmaku_categories": options.get("danmaku_categories") or [], "options": options,
        }
        sid = await self.create_session(
            platform=target.platform, room_key=target.target_id, task_id=int(task["id"]),
            quality=str(new_task_payload["quality"]), record_enabled=bool(new_task_payload["record"]),
            danmaku_enabled=bool(new_task_payload["danmaku"]),
            danmaku_categories=list(new_task_payload["danmaku_categories"]),
            options={"url": target.url, **new_task_payload["options"]},
        )
        task_obj = await self.spawn(sid)
        return await task_obj

    async def stop_session(self, session_id: int, *, reason: str = "用户停止", status: str = "stopped") -> None:
        session = await self.db.get_live_session(session_id)
        if not session:
            return
        ev = self._stop_events.get(session_id)
        if ev:
            ev.set()
        runner = self._runners.get(session_id)
        if runner and not runner.done():
            try:
                await asyncio.wait_for(asyncio.shield(runner), timeout=8.0)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                if not runner.done():
                    runner.cancel()
        else:
            if session["status"] in ACTIVE_STATUSES:
                await self.db.update_live_session(session_id, status=status, error=reason, ended_at=now_ts())
                if session.get("task_id"):
                    cur = await self.db.get_task(int(session["task_id"]))
                    if cur and cur["status"] == "running":
                        await self.db.update_task(int(session["task_id"]), status="completed", progress=100, finished_at=now_ts(),
                                                   result={"session_id": session_id, "status": status, "reason": reason})
        self._publish("live.ended", session_id=session_id, status=status, reason=reason)

    # ------------------------------------------------------------------ 主循环
    async def _run_session(self, session_id: int) -> dict[str, Any]:
        session = await self.db.get_live_session(session_id)
        if not session:
            raise PlatformError("直播会话不存在")
        platform = session["platform"]
        task_id = int(session["task_id"]) if session.get("task_id") else None
        adapter = self.rt.registry.get(platform)
        stop_event = self._stop_events.setdefault(session_id, asyncio.Event())
        room_key = session["room_key"]
        fetch_key = room_key
        if platform == "kuaishou" and str((session.get("options") or {}).get("url") or "").startswith("http"):
            fetch_key = str((session.get("options") or {}).get("url") or "")
        record_dir: Path | None = Path(session["record_dir"]) if session.get("record_dir") else None
        options = dict(session.get("options") or {})
        try:
            segment_seconds = max(2, min(3600, int(options.get("segment_seconds") or getattr(self.settings, "segment_seconds", 10) or 10)))
        except (TypeError, ValueError):
            segment_seconds = 10
        try:
            segment_max_mb = float(options.get("segment_max_mb") if options.get("segment_max_mb") is not None else getattr(self.settings, "segment_max_mb", 0) or 0)
        except (TypeError, ValueError):
            segment_max_mb = 0.0
        segment_max_bytes = int(segment_max_mb * 1024 * 1024) if segment_max_mb > 0 else 0
        if options.get("segment_max_bytes"):
            try:
                segment_max_bytes = max(0, int(options.get("segment_max_bytes")))
            except (TypeError, ValueError):
                pass
        try:
            stall_seconds = max(15.0, float(options.get("stall_seconds") or getattr(self.settings, "live_stall_seconds", 38.0) or 38.0))
        except (TypeError, ValueError):
            stall_seconds = 38.0
        grace = self._grace_seconds(platform)
        poll_interval = self._poll_interval(platform)
        cursor = dict(options.get("danmaku_cursor") or {})
        danmaku_task: asyncio.Task | None = None
        latest_room: dict[str, Any] = {}
        has_been_live = False
        offline_since: float | None = None
        reconnect_count = int(session.get("reconnect_count") or 0)
        backoff = 2.0
        final_status = "offline"
        final_error = ""
        stop_requested = False
        last_heartbeat = 0.0
        session_started = time.monotonic()

        async def persist_cursor(force: bool = False) -> None:
            nonlocal cursor
            if not cursor:
                return
            options["danmaku_cursor"] = cursor
            await self.db.update_live_session(session_id, options=options, last_heartbeat_at=now_ts())

        try:
            while not stop_event.is_set():
                nowm = time.monotonic()
                if nowm - last_heartbeat > 3.0:
                    last_heartbeat = nowm
                    await self.db.update_live_session(session_id, last_heartbeat_at=now_ts())
                    if task_id:
                        await self.db.update_task(task_id, heartbeat_at=now_ts())
                room = None
                try:
                    room = await adapter.fetch_live_room(fetch_key, need_streams=bool(session["record_enabled"]))
                except (OfflineError, NeedCaptchaError, RiskControlError, PlatformError, StreamKeeperError) as exc:
                    if isinstance(exc, (NeedCaptchaError, RiskControlError)):
                        await self._log(session_id, f"直播房间刷新受限：{exc.message}", level="warn", task_id=task_id)
                    room = None
                except Exception as exc:
                    logger.warning("直播房间刷新异常：%s", exc)
                    room = None

                if room and room.is_live:
                    has_been_live = True
                    offline_since = None
                    backoff = 2.0
                    latest_room["room"] = room
                    await self.db.update_live_session(
                        session_id, room_id=room.room_id or session.get("room_id") or "", title=room.title or session.get("title") or "",
                        anchor_id=room.anchor_id or session.get("anchor_id") or "", anchor_name=room.anchor_name or session.get("anchor_name") or "",
                        anchor_avatar=room.anchor_avatar or "", cover_url=room.cover_url or "", online_count=room.online_count,
                        danmaku_available=1 if room.danmaku_available else 0, danmaku_note=room.danmaku_note or "",
                    )
                    self._publish("live.room", session_id=session_id, platform=platform, room_id=room.room_id, title=room.title,
                                  anchor_name=room.anchor_name, online_count=room.online_count, status="live")
                    # 弹幕协程
                    if session["danmaku_enabled"] and room.danmaku_available and danmaku_task is None or (danmaku_task is not None and danmaku_task.done() and not stop_event.is_set() and room.danmaku_available):
                        if room.danmaku_available:
                            poller = adapter.make_danmaku_poller({"room_id": room.room_id, "room_key": room_key, "platform": platform, "url": options.get("url") or ""})
                            if poller is not None:
                                danmaku_task = asyncio.create_task(
                                    self._danmaku_loop(session_id, task_id, platform, poller, stop_event,
                                                       cursor, session["danmaku_categories"], persist_cursor),
                                    name=f"danmaku-{session_id}",
                                )
                    if session["danmaku_enabled"] and not room.danmaku_available and not session.get("danmaku_note"):
                        await self._log(session_id, "该平台/房间游客态不支持弹幕，已降级为仅录制直播流" + (f"：{room.danmaku_note}" if room.danmaku_note else ""),
                                        level="warn", task_id=task_id)

                    if not session["record_enabled"]:
                        await self.db.update_live_session(session_id, status="live", error="")
                        await self._sleep_or_stop(stop_event, 4.0)
                        continue

                    chosen = adapter.quality_plan(room.streams, session.get("quality_requested") or "best")
                    if chosen is None:
                        await self.db.update_live_session(session_id, status="reconnecting", error="未找到可用直播流，稍后重试")
                        await self._sleep_or_stop(stop_event, min(backoff, 8.0))
                        backoff = min(30.0, backoff * 1.4)
                        continue
                    display_title = room.title or room.anchor_name or room_key
                    record_dir = await self._ensure_session_record_dir(session, room, record_dir)
                    await self.db.update_live_session(
                        session_id, status="live", quality_actual=chosen.quality, stream_url=chosen.url,
                        room_id=room.room_id or "", title=room.title or session.get("title") or "",
                        anchor_name=room.anchor_name or session.get("anchor_name") or "", error="",
                    )
                    seg_plan = f"分段 {segment_seconds}s" + (f" / 单片上限 {segment_max_mb:g}MB" if segment_max_bytes else " / 不限制单文件大小")
                    await self._log(session_id, f"开始录制：{display_title[:30]} | 画质 {chosen.label}（{chosen.quality}/{chosen.media_type}）| {seg_plan}", task_id=task_id)
                    self._publish("live.recording", session_id=session_id, platform=platform, quality=chosen.quality,
                                  label=chosen.label, media_type=chosen.media_type, title=room.title,
                                  segment_seconds=segment_seconds, segment_max_mb=round(segment_max_bytes / 1048576, 2) if segment_max_bytes else 0)
                    reason, detail = await self._record_round(
                        session_id, platform, room_key, adapter, chosen, stop_event, record_dir, task_id, room,
                        segment_seconds=segment_seconds, segment_max_bytes=segment_max_bytes, stall_seconds=stall_seconds,
                    )
                    if stop_event.is_set() or reason == "stopped":
                        stop_requested = True
                        final_status = "stopped"
                        break
                    if reason == "rotate":
                        # 达到单文件大小上限：无损切换新文件，不累计重连次数，不进入退避
                        await self._log(session_id, f"单文件达到大小上限，切换新分段继续录制（{detail}）", task_id=task_id)
                        self._publish("live.segment_rotated", session_id=session_id, reason=detail)
                        continue
                    if reason == "offline":
                        final_status = "offline"
                        final_error = "直播间已下播"
                        await self._log(session_id, "检测到主播已下播，录制结束", task_id=task_id)
                        break
                    # 断线/抖动/卡顿：刷新房间并重连
                    reconnect_count += 1
                    backoff = min(30.0, max(2.0, backoff * 1.5))
                    await self.db.update_live_session(session_id, status="reconnecting", reconnect_count=reconnect_count,
                                                      error=f"直播流中断（{detail}），{backoff:.0f}s 后重连")
                    await self._log(session_id, f"直播流中断（{detail}），第 {reconnect_count} 次重连，等待 {backoff:.0f}s", level="warn", task_id=task_id)
                    self._publish("live.reconnecting", session_id=session_id, reason=detail, reconnect_count=reconnect_count)
                    await self._sleep_or_stop(stop_event, backoff)
                    continue

                # 房间不可用 / 已下播
                if offline_since is None:
                    offline_since = time.monotonic()
                elapsed = time.monotonic() - offline_since
                await self.db.update_live_session(session_id, status="reconnecting" if has_been_live else "starting",
                                                  error="暂未获取到有效直播流，正在等待开播")
                if elapsed >= grace:
                    final_status = "offline" if has_been_live else "failed"
                    final_error = "直播已下播" if has_been_live else "直播间未开播、不存在或平台风控限制"
                    await self._log(session_id, final_error, level="warn", task_id=task_id)
                    break
                await self._sleep_or_stop(stop_event, min(3.0, grace - elapsed + 0.2))
        except asyncio.CancelledError:
            stop_requested = True
            final_status = "stopped"
            await self.db.update_live_session(session_id, status="stopped", error="任务被取消", ended_at=now_ts())
            raise
        except Exception as exc:
            logger.exception("直播会话 %s 异常", session_id)
            final_status = "failed"
            final_error = f"录制异常：{exc}"
        finally:
            stop_event.set()
            if danmaku_task is not None and not danmaku_task.done():
                danmaku_task.cancel()
                with contextlib.suppress(Exception):
                    await danmaku_task
            options.pop("danmaku_cursor", None)
            if cursor:
                options["danmaku_cursor"] = cursor
            # 汇总片段大小
            segments = await self.db.list_live_segments(session_id)
            for seg in segments:
                p = Path(seg["path"])
                if p.exists():
                    size = p.stat().st_size
                    await self.db.update_live_segment(int(seg["id"]), size_bytes=size, ended_at=seg.get("ended_at") or now_ts())
            if session.get("task_id") and final_status in {"offline", "failed", "stopped"}:
                cur = await self.db.get_task(int(session["task_id"]))
                if cur and cur["status"] == "running":
                    # TaskEngine 返回值会决定最终状态；单独停止时在这里收尾
                    pass
            await self.db.update_live_session(session_id, status=final_status, ended_at=now_ts(), last_heartbeat_at=now_ts(),
                                              error=final_error, options={k: v for k, v in options.items() if k != "danmaku_cursor"})
            # 游标单独写入一次，供重启续接；status 已终止后仍可保留
            final_session = await self.db.get_live_session(session_id)
            if cursor and final_session and final_status in {"offline", "failed"}:
                merged = dict(final_session.get("options") or {})
                merged["danmaku_cursor"] = cursor
                await self.db.update_live_session(session_id, options=merged)
            self._publish("live.ended", session_id=session_id, status=final_status, error=final_error)
        result = {
            "session_id": session_id, "platform": platform, "room_key": room_key, "status": final_status,
            "error": final_error, "reconnects": reconnect_count, "duration_s": round(time.monotonic() - session_started, 1),
            "segments": len(await self.db.list_live_segments(session_id)), "record_dir": str(record_dir) if record_dir else "",
        }
        self._results[session_id] = result
        return result

    async def _sleep_or_stop(self, stop_event: asyncio.Event, seconds: float) -> None:
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=max(0.05, seconds))

    # ------------------------------------------------------------------ ffmpeg 录制
    def _ffmpeg_input_headers(self, platform: str, stream: Any) -> tuple[str, str]:
        ua = PROFILE_UA if platform == "douyin" else DESKTOP_UA
        referer = f"https://live.douyin.com/" if platform == "douyin" else "https://live.kuaishou.com/"
        h = getattr(stream, "headers", None) or {}
        ua = h.get("user-agent") or ua
        referer = h.get("referer") or referer
        return ua, referer

    async def _record_round(
        self, session_id: int, platform: str, room_key: str, adapter: Any, stream: Any,
        stop_event: asyncio.Event, record_dir: Path, task_id: int | None, room: Any,
        segment_seconds: int = 10, segment_max_bytes: int = 0, stall_seconds: float = 38.0,
    ) -> tuple[str, str]:
        record_dir.mkdir(parents=True, exist_ok=True)
        existing_files = {p.name for p in record_dir.glob("seg_*.ts")}
        existing_segments = await self.db.list_live_segments(session_id)
        seq_counter = len(existing_segments)
        round_tag = f"r{seq_counter + 1:03d}"
        segment_map: dict[str, int] = {}
        last_sizes: dict[str, int] = {}
        last_seen: dict[str, float] = {}
        ended: set[str] = set()
        ua, referer = self._ffmpeg_input_headers(platform, stream)
        pattern = str(record_dir / f"seg_%Y%m%d_%H%M%S_{round_tag}_%03d.ts")
        cmd = [
            self.settings.ffmpeg_bin, "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
            "-user_agent", ua, "-referer", referer,
            "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5", "-rw_timeout", "15000000",
            "-i", stream.url, "-map", "0", "-c", "copy", "-f", "segment",
            "-segment_time", str(max(2, min(3600, int(segment_seconds)))),
            "-segment_format", "mpegts", "-reset_timestamps", "1", "-strftime", "1", pattern,
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            return "stopped", "未找到 ffmpeg，可安装 ffmpeg 或配置 STREAMKEEPER_FFMPEG_BIN"
        stderr_tail: deque[str] = deque(maxlen=25)

        async def read_stderr() -> None:
            try:
                assert proc.stderr is not None
                while True:
                    line = await proc.stderr.readline()
                    if not line:
                        break
                    txt = line.decode("utf-8", errors="replace").strip()
                    if txt:
                        stderr_tail.append(txt[:300])
            except Exception:
                pass

        stderr_task = asyncio.create_task(read_stderr(), name=f"ffmpeg-stderr-{session_id}")
        watcher_stop = asyncio.Event()

        async def watch_segments() -> None:
            nonlocal seq_counter
            while not watcher_stop.is_set():
                try:
                    now = time.time()
                    for p in sorted(record_dir.glob("seg_*.ts"), key=lambda x: x.stat().st_mtime):
                        name = p.name
                        if name in existing_files:
                            continue
                        try:
                            size = p.stat().st_size
                        except OSError:
                            continue
                        if size <= 0:
                            continue
                        if name not in segment_map:
                            seq_counter += 1
                            try:
                                seg_id = await self.db.add_live_segment(
                                    session_id, str(p), quality=stream.quality, size_bytes=size, format_="ts", sequence=seq_counter,
                                )
                            except Exception:
                                seg_id = 0
                            segment_map[name] = seg_id
                            last_sizes[name] = size
                            last_seen[name] = now
                            self._publish("live.segment", session_id=session_id, path=str(p), quality=stream.quality, size_bytes=size, sequence=seq_counter)
                        else:
                            last = last_sizes.get(name, 0)
                            if size != last:
                                last_sizes[name] = size
                                last_seen[name] = now
                                seg_id = segment_map.get(name, 0)
                                if seg_id:
                                    await self.db.update_live_segment(seg_id, size_bytes=size)
                            elif name not in ended and now - last_seen.get(name, now) > 3.0:
                                ended.add(name)
                                seg_id = segment_map.get(name, 0)
                                if seg_id:
                                    await self.db.update_live_segment(seg_id, size_bytes=size, ended_at=int(last_seen[name]))
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("直播片段监听异常")
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(watcher_stop.wait(), timeout=1.2)

        watch_task = asyncio.create_task(watch_segments(), name=f"segment-watch-{session_id}")
        last_growth = time.monotonic()
        last_total = 0
        last_room_check = time.monotonic()
        reason = "exited"
        detail = ""
        try:
            while True:
                if stop_event.is_set():
                    reason, detail = "stopped", "用户停止"
                    await self._terminate_process(proc)
                    break
                if proc.returncode is not None:
                    reason = "exited"
                    detail = "ffmpeg 退出"
                    break
                await asyncio.sleep(0.8)
                try:
                    total = sum(p.stat().st_size for p in record_dir.glob("seg_*.ts") if p.name not in existing_files)
                except OSError:
                    total = last_total
                nowm = time.monotonic()
                if total > last_total + 512:
                    last_total = total
                    last_growth = nowm
                elif nowm - last_growth > stall_seconds:
                    reason, detail = "stall", f"直播流卡顿无数据超过 {int(stall_seconds)}s"
                    await self._log(session_id, detail, level="warn", task_id=task_id)
                    await self._terminate_process(proc)
                    break
                # 按单文件大小分段：监控当前正在写入的最新片段，超过上限就优雅收尾并立即开新分段
                if segment_max_bytes > 0:
                    try:
                        candidates = [p for p in record_dir.glob("seg_*.ts") if p.name not in existing_files]
                        if candidates:
                            active = max(candidates, key=lambda x: x.stat().st_mtime)
                            active_size = active.stat().st_size
                            if active_size >= segment_max_bytes:
                                reason, detail = "rotate", f"{active.name} 已达 {active_size} 字节（上限 {segment_max_bytes}）"
                                self._publish("live.segment_rotating", session_id=session_id, path=str(active), size_bytes=active_size)
                                await self._terminate_process(proc)
                                break
                    except OSError:
                        pass
                await self.db.update_live_session(session_id, last_heartbeat_at=now_ts())
                if task_id:
                    await self.db.update_task(task_id, heartbeat_at=now_ts(), progress=50)
                # 定期检查房间是否下播
                if nowm - last_room_check > 18.0:
                    last_room_check = nowm
                    try:
                        latest = await adapter.fetch_live_room(room_key, need_streams=False)
                        if latest and not latest.is_live:
                            reason, detail = "offline", "主播已下播"
                            await self._log(session_id, "房间状态变为下播，正在结束录制", task_id=task_id)
                            await self._terminate_process(proc)
                            break
                    except Exception:
                        pass
            if proc.returncode is None:
                await self._terminate_process(proc)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=3.0)
        finally:
            watcher_stop.set()
            with contextlib.suppress(Exception):
                await watch_task
            with contextlib.suppress(Exception):
                await asyncio.wait_for(stderr_task, timeout=2.0)
            # 最后再同步一次片段
            try:
                now = time.time()
                for name, seg_id in segment_map.items():
                    p = record_dir / name
                    if not seg_id or not p.exists():
                        continue
                    size = p.stat().st_size
                    await self.db.update_live_segment(seg_id, size_bytes=size, ended_at=None if name not in ended else int(last_seen.get(name, now)))
            except Exception:
                pass
        if reason == "exited" and stderr_tail and detail == "ffmpeg 退出":
            detail = f"ffmpeg 退出：{stderr_tail[-1][:120]}"
        return reason, detail

    async def _terminate_process(self, proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is not None:
            return
        try:
            proc.send_signal(signal.SIGINT)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=6.0)
            return
        except asyncio.TimeoutError:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=2.0)

    # ------------------------------------------------------------------ 弹幕轮询
    async def _danmaku_loop(
        self, session_id: int, task_id: int | None, platform: str, poller: Any, stop_event: asyncio.Event,
        cursor_ref: dict[str, Any], categories: list[str], persist_cursor: Any,
    ) -> None:
        rules = self._rules(platform)
        poll_interval = self._poll_interval(platform)
        allowed = {str(c) for c in (categories or []) if str(c)}
        errors = 0
        last_persist = time.monotonic()
        cursor = dict(cursor_ref)
        while not stop_event.is_set():
            started = time.monotonic()
            extra_sleep = 0.0
            try:
                result = await poller.poll(cursor)
                errors = 0
                if result.cursor:
                    cursor.clear()
                    cursor.update(result.cursor)
                    cursor_ref.clear()
                    cursor_ref.update(cursor)
                    if time.monotonic() - last_persist > 4.0:
                        last_persist = time.monotonic()
                        await persist_cursor()
                events = result.events or []
                if result.room is not None and hasattr(result.room, "is_live") and result.room.is_live is False:
                    extra_sleep = poll_interval
                if events:
                    normalized: list[dict[str, Any]] = []
                    for i, e in enumerate(events):
                        cat = str(e.get("category") or "chat")
                        if allowed and cat not in allowed:
                            continue
                        ts_ms = int(e.get("ts_ms") or time.time() * 1000)
                        eid = str(e.get("event_id") or "")
                        if not eid:
                            digest = hashlib.sha1(f"{cat}|{e.get('user_id','')}|{e.get('text','')}|{ts_ms}|{i}".encode()).hexdigest()[:16]
                            eid = f"{cat}:{digest}"
                        payload = e.get("payload") if isinstance(e.get("payload"), dict) else {
                            k: v for k, v in e.items() if k not in {"platform", "room_id", "event_id", "category", "user_id", "user_name", "text", "ts_ms", "payload"}
                        }
                        normalized.append({
                            "platform": platform, "room_id": str(e.get("room_id") or ""), "event_id": eid[:120],
                            "category": cat, "user_id": str(e.get("user_id") or ""), "user_name": str(e.get("user_name") or ""),
                            "text": str(e.get("text") or ""), "payload": payload, "ts_ms": ts_ms,
                        })
                    if normalized:
                        added = await self.db.add_danmaku(session_id, normalized)
                        if added:
                            self._publish("live.danmaku", session_id=session_id, platform=platform, added=added,
                                          total=len(normalized), events=normalized[-40:])
            except OfflineError as exc:
                await self._log(session_id, f"弹幕连接提示直播已结束：{exc.message}", task_id=task_id)
                break
            except NeedCaptchaError as exc:
                errors += 1
                extra_sleep = min(30.0, 4.0 * errors)
                if errors <= 2:
                    await self._log(session_id, f"弹幕接口要求验证码，稍后重试：{exc.message}", level="warn", task_id=task_id)
            except RiskControlError as exc:
                errors += 1
                extra_sleep = min(45.0, 5.0 * errors)
                if errors <= 3:
                    await self._log(session_id, f"弹幕接口风控：{exc.message}", level="warn", task_id=task_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                errors += 1
                extra_sleep = min(20.0, 1.5 * (2 ** min(errors, 4)))
                if errors in {1, 4}:
                    await self._log(session_id, f"弹幕轮询异常（第 {errors} 次）：{exc}", level="warn", task_id=task_id)
            elapsed = time.monotonic() - started
            delay = extra_sleep if extra_sleep else max(0.15, poll_interval - elapsed)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
        with contextlib.suppress(Exception):
            await persist_cursor()