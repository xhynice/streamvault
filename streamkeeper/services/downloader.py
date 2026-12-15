"""可断点续传的下载调度器：HTTP Range、原子落盘、暂停/取消/重试与任务联动。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from streamkeeper.core.errors import DownloadError
from streamkeeper.db.database import now_ts

logger = logging.getLogger(__name__)


class _JobPaused(Exception):
    pass


class _JobCancelled(Exception):
    pass


def _parse_content_range(value: str | None) -> tuple[int, int, int]:
    """返回 (start, end, total)；total 未知时为 0。"""
    if not value:
        return 0, 0, 0
    m = re.match(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", value.strip())
    if not m:
        m2 = re.match(r"bytes\s+\*/(\d+)", value.strip())
        if m2:
            return 0, 0, int(m2.group(1))
        return 0, 0, 0
    return int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) != "*" else 0


class ResumableDownloader:
    def __init__(self, *, settings: Any, db: Any, bus: Any) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self._http: httpx.AsyncClient | None = None
        self._dispatch_task: asyncio.Task | None = None
        self._active: dict[int, asyncio.Task] = {}
        self._wake = asyncio.Event()
        self._shutdown = False

    async def start(self) -> None:
        self._shutdown = False
        # 上次进程异常退出时残留的 downloading 任务重新排队，依靠 .part + Range 续传
        await self.db.execute("UPDATE download_jobs SET status='pending', updated_at=? WHERE status='downloading'", (now_ts(),))
        if self._dispatch_task is None or self._dispatch_task.done():
            self._dispatch_task = asyncio.create_task(self._dispatch_loop(), name="download-dispatcher")

    async def close(self) -> None:
        self._shutdown = True
        self._wake.set()
        if self._dispatch_task:
            self._dispatch_task.cancel()
            try:
                await self._dispatch_task
            except (asyncio.CancelledError, Exception):
                pass
            self._dispatch_task = None
        active = list(self._active.values())
        for t in active:
            t.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        self._active.clear()
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            kwargs: dict[str, Any] = {
                "timeout": httpx.Timeout(35.0, connect=15.0, read=60.0),
                "follow_redirects": True,
                "limits": httpx.Limits(max_connections=16, max_keepalive_connections=8),
            }
            if getattr(self.settings, "proxy", None):
                kwargs["proxy"] = self.settings.proxy
            self._http = httpx.AsyncClient(**kwargs)
        return self._http

    def wake(self) -> None:
        self._wake.set()

    async def enqueue(
        self, *, platform: str, source_url: str, target_path: str, part_path: str = "", work_id: str = "",
        comment_id: str = "", asset_type: str = "video", quality: str = "", label: str = "",
        task_id: int | None = None, priority: int = 5, headers: dict[str, str] | None = None,
        max_attempts: int = 5,
    ) -> int:
        Path(target_path).parent.mkdir(parents=True, exist_ok=True)
        part = part_path or (target_path + ".part")
        job_id = await self.db.create_download(
            platform=platform, source_url=source_url, target_path=target_path, part_path=part, work_id=work_id,
            comment_id=comment_id, asset_type=asset_type, quality=quality, label=label, task_id=task_id,
            priority=priority, headers=headers, max_attempts=max_attempts,
        )
        self.wake()
        return job_id

    async def _dispatch_loop(self) -> None:
        try:
            while not self._shutdown:
                try:
                    self._wake.clear()
                    for job_id, t in list(self._active.items()):
                        if t.done():
                            self._active.pop(job_id, None)
                    capacity = max(1, int(getattr(self.settings, "download_concurrency", 3)))
                    while len(self._active) < capacity:
                        jobs = await self.db.next_download_jobs(limit=capacity + 2)
                        picked = None
                        for j in jobs:
                            if int(j["id"]) not in self._active:
                                picked = j
                                break
                        if not picked:
                            break
                        jid = int(picked["id"])
                        if await self.db.claim_download(jid):
                            self._active[jid] = asyncio.create_task(self._run_job(jid), name=f"download-{jid}")
                        else:
                            continue
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=0.5)
                    except asyncio.TimeoutError:
                        pass
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("下载调度循环异常")
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            return

    async def _run_job(self, job_id: int) -> None:
        try:
            while not self._shutdown:
                job = await self.db.get_download(job_id)
                if not job or job["status"] not in {"downloading"}:
                    return
                try:
                    await self._stream_once(job)
                    return
                except _JobPaused:
                    await self.db.update_download(job_id, status="paused", error="")
                    await self._refresh_work_status(job["platform"], job["work_id"])
                    return
                except _JobCancelled:
                    await self.db.update_download(job_id, status="cancelled", error="已取消")
                    await self._refresh_work_status(job["platform"], job["work_id"])
                    return
                except asyncio.CancelledError:
                    cur = await self.db.get_download(job_id)
                    if cur and cur["status"] == "downloading":
                        await self.db.update_download(job_id, status="paused", error="服务中断，等待续传")
                    raise
                except DownloadError as exc:
                    attempt = int(job.get("attempts") or 1)
                    max_attempts = int(job.get("max_attempts") or 5)
                    if not exc.retryable or attempt >= max_attempts:
                        await self.db.update_download(job_id, status="failed", error=exc.message[:500])
                        await self._refresh_work_status(job["platform"], job["work_id"])
                        self._publish("download.failed", job_id=job_id, work_id=job["work_id"], platform=job["platform"], error=exc.message)
                        return
                    await self.db.update_download(job_id, error=f"重试中（{attempt}/{max_attempts}）：{exc.message[:200]}")
                    await self._refresh_work_status(job["platform"], job["work_id"])
                    await asyncio.sleep(min(10.0, 1.2 * attempt))
                except Exception as exc:  # 未知错误也做有限重试
                    logger.exception("下载任务 %s 异常", job_id)
                    attempt = int(job.get("attempts") or 1)
                    max_attempts = int(job.get("max_attempts") or 5)
                    if attempt >= max_attempts:
                        await self.db.update_download(job_id, status="failed", error=str(exc)[:500])
                        await self._refresh_work_status(job["platform"], job["work_id"])
                        return
                    await asyncio.sleep(min(8.0, 1.0 * attempt))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("下载任务 %s 循环异常", job_id)

    async def _check_job_state(self, job_id: int) -> dict[str, Any]:
        job = await self.db.get_download(job_id)
        if not job:
            raise _JobCancelled()
        if job["status"] == "paused":
            raise _JobPaused()
        if job["status"] in {"cancelled", "completed", "failed"}:
            raise _JobCancelled() if job["status"] != "failed" else DownloadError(job.get("error") or "下载失败")
        return job

    async def _stream_once(self, job: dict[str, Any]) -> None:
        job_id = int(job["id"])
        target = Path(job["target_path"])
        part = Path(job["part_path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        part.parent.mkdir(parents=True, exist_ok=True)
        existing = part.stat().st_size if part.exists() else 0
        headers: dict[str, str] = dict(job.get("headers") or {})
        headers.setdefault("accept", "*/*")
        if existing > 0:
            headers["range"] = f"bytes={existing}-"
            if job.get("etag"):
                headers["if-range"] = job["etag"]
            elif job.get("last_modified"):
                headers["if-range"] = job["last_modified"]
        client = await self._client()
        try:
            async with client.stream("GET", job["source_url"], headers=headers) as res:
                if res.status_code in {403, 404, 410}:
                    raise DownloadError(f"源地址返回 HTTP {res.status_code}", retryable=False)
                if res.status_code == 416 and existing > 0:
                    _, _, total = _parse_content_range(res.headers.get("content-range"))
                    if total and existing >= total:
                        await self._finalize(job, part, target, existing)
                        return
                    # Range 不可续，清理后重下
                    try:
                        part.unlink()
                    except OSError:
                        pass
                    raise DownloadError("Range 续传位置无效，将重新下载", retryable=True)
                if res.status_code == 429 or res.status_code >= 500:
                    raise DownloadError(f"CDN 返回 HTTP {res.status_code}", retryable=True)
                if res.status_code not in {200, 206}:
                    raise DownloadError(f"CDN 返回意外状态码 HTTP {res.status_code}", retryable=False)

                if res.status_code == 200:
                    # 服务端不支持 Range 或文件已变化：从头写入
                    existing = 0
                    mode = "wb"
                    total = int(res.headers.get("content-length") or 0)
                else:
                    start, _, total = _parse_content_range(res.headers.get("content-range"))
                    if start != existing:
                        # 偏移不一致，保守重下
                        existing = 0
                        mode = "wb"
                    else:
                        mode = "ab"
                    if not total:
                        total = existing + int(res.headers.get("content-length") or 0)
                etag = res.headers.get("etag") or job.get("etag") or ""
                last_modified = res.headers.get("last-modified") or job.get("last_modified") or ""
                downloaded = existing
                await self.db.update_download(job_id, downloaded_bytes=downloaded, total_bytes=total, etag=etag, last_modified=last_modified, error="")
                last_flush = time.monotonic()
                last_check = last_flush
                chunk_count = 0
                with open(part, mode) as fh:
                    async for chunk in res.aiter_bytes(64 * 1024):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        downloaded += len(chunk)
                        chunk_count += 1
                        now = time.monotonic()
                        if now - last_check > 0.6:
                            await self._check_job_state(job_id)
                            last_check = now
                        if now - last_flush > 0.45:
                            fh.flush()
                            await self.db.update_download(job_id, downloaded_bytes=downloaded, total_bytes=total or downloaded)
                            self._publish("download.progress", job_id=job_id, task_id=job.get("task_id"), platform=job["platform"],
                                          work_id=job["work_id"], downloaded_bytes=downloaded, total_bytes=total,
                                          status="downloading", asset_type=job["asset_type"], label=job.get("label") or "")
                            last_flush = now
                if total and downloaded < total:
                    raise DownloadError(f"连接提前结束（{downloaded}/{total} 字节），将续传", retryable=True)
                if downloaded <= 0:
                    raise DownloadError("下载内容为空", retryable=True)
                await self._finalize(job, part, target, downloaded)
        except httpx.TimeoutException as exc:
            raise DownloadError(f"下载超时：{exc.__class__.__name__}", retryable=True) from exc
        except httpx.TransportError as exc:
            raise DownloadError(f"网络中断：{exc.__class__.__name__}", retryable=True) from exc
        except OSError as exc:
            raise DownloadError(f"写入失败：{exc}", retryable=False) from exc

    async def _finalize(self, job: dict[str, Any], part: Path, target: Path, size: int) -> None:
        job_id = int(job["id"])
        os.replace(part, target)
        checksum = ""
        # 仅对较小文件做自动 sha256，避免大视频额外 IO；需要校验时可由任务指定 checksum
        if job.get("checksum"):
            checksum = job["checksum"]
        elif size <= 8 * 1024 * 1024:
            h = hashlib.sha256()
            with open(target, "rb") as fh:
                for block in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(block)
            checksum = h.hexdigest()
        await self.db.update_download(
            job_id, status="completed", downloaded_bytes=size, total_bytes=size, checksum=checksum,
            completed_at=now_ts(), error="",
        )
        await self.db.upsert_media_asset({
            "platform": job["platform"], "work_id": job.get("work_id") or "", "comment_id": job.get("comment_id") or "",
            "asset_type": job["asset_type"], "quality": job.get("quality") or "", "source_url": job["source_url"],
            "local_path": str(target), "size_bytes": size, "sha256": checksum, "status": "saved",
        })
        await self._refresh_work_status(job["platform"], job.get("work_id") or "")
        self._publish("download.completed", job_id=job_id, task_id=job.get("task_id"), platform=job["platform"],
                      work_id=job.get("work_id") or "", asset_type=job["asset_type"], quality=job.get("quality") or "",
                      label=job.get("label") or "", path=str(target), size_bytes=size)

    async def _refresh_work_status(self, platform: str, work_id: str) -> None:
        if not work_id:
            return
        rows = await self.db.fetchall("SELECT status FROM download_jobs WHERE platform=? AND work_id=?", (platform, work_id))
        if not rows:
            return
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        total = len(rows)
        if counts.get("downloading"):
            status = "downloading"
        elif counts.get("pending"):
            status = "queued"
        elif counts.get("paused"):
            status = "partial"
        elif counts.get("failed"):
            status = "failed" if counts.get("failed", 0) and not counts.get("completed") else "partial"
        elif counts.get("completed", 0) == total:
            status = "completed"
        else:
            status = "partial"
        await self.db.execute("UPDATE works SET download_status=?, updated_at=? WHERE platform=? AND work_id=?", (status, now_ts(), platform, work_id))

    def _publish(self, event: str, **payload: Any) -> None:
        if self.bus:
            self.bus.publish(event, **payload)

    async def wait_jobs(self, job_ids: list[int], *, task_id: int | None = None, check_task: Any = None) -> dict[str, Any]:
        """等待一批下载任务进入终态；期间持续刷新父任务进度。check_task 可返回 'pause'/'cancel' 进行联动。"""
        ids = [int(x) for x in job_ids]
        if not ids:
            return {"completed": 0, "failed": 0, "paused": 0, "cancelled": 0, "jobs": []}
        last_progress_update = 0.0
        while True:
            jobs = []
            for jid in ids:
                j = await self.db.get_download(jid)
                if j:
                    jobs.append(j)
            active = [j for j in jobs if j["status"] in {"pending", "downloading"}]
            if check_task is not None:
                action = await check_task()
                if action in {"pause", "cancel"}:
                    await self.cancel_task_jobs(int(task_id), pause=(action == "pause")) if task_id else None
            if task_id is not None and time.monotonic() - last_progress_update > 0.8:
                last_progress_update = time.monotonic()
                done_bytes = sum(int(j.get("downloaded_bytes") or 0) for j in jobs)
                total_bytes = sum(int(j.get("total_bytes") or 0) for j in jobs if j.get("total_bytes"))
                finished = sum(1 for j in jobs if j["status"] in {"completed", "failed", "paused", "cancelled"})
                pct = min(99.0, (finished / max(1, len(ids))) * 80.0 + (min(1.0, done_bytes / total_bytes) * 19.0 if total_bytes else 0.0))
                await self.db.update_task(task_id, progress=round(pct, 1), heartbeat_at=now_ts())
            if not active:
                summary = {"completed": 0, "failed": 0, "paused": 0, "cancelled": 0, "jobs": jobs}
                for j in jobs:
                    key = j["status"] if j["status"] in {"completed", "failed", "paused", "cancelled"} else "failed"
                    summary[key] += 1
                return summary
            await asyncio.sleep(0.35)

    async def pause_job(self, job_id: int) -> None:
        job = await self.db.get_download(job_id)
        if job and job["status"] in {"pending", "downloading"}:
            await self.db.update_download(job_id, status="paused")
            await self._refresh_work_status(job["platform"], job["work_id"])

    async def resume_job(self, job_id: int) -> None:
        job = await self.db.get_download(job_id)
        if job and job["status"] in {"paused", "failed", "cancelled"}:
            await self.db.update_download(job_id, status="pending", error="", attempts=0, max_attempts=max(5, int(job.get("max_attempts") or 5)))
            self.wake()

    async def cancel_job(self, job_id: int) -> None:
        job = await self.db.get_download(job_id)
        if job and job["status"] in {"pending", "downloading", "paused"}:
            await self.db.update_download(job_id, status="cancelled", error="已取消")
            part = Path(job.get("part_path") or "")
            if part.exists() and job["status"] != "downloading":
                try:
                    part.unlink()
                except OSError:
                    pass
            await self._refresh_work_status(job["platform"], job["work_id"])

    async def cancel_task_jobs(self, task_id: int, *, pause: bool = False) -> int:
        status = "paused" if pause else "cancelled"
        rows = await self.db.fetchall("SELECT id FROM download_jobs WHERE task_id=? AND status IN ('pending','downloading')", (task_id,))
        for r in rows:
            await self.db.update_download(int(r["id"]), status=status, error="任务已暂停" if pause else "任务已取消")
        await self.db.execute(
            "UPDATE download_jobs SET status=?, updated_at=? WHERE task_id=? AND status='pending'", (status, now_ts(), task_id)
        )
        return len(rows)

    async def resume_task_jobs(self, task_id: int) -> int:
        rows = await self.db.fetchall("SELECT id FROM download_jobs WHERE task_id=? AND status='paused'", (task_id,))
        await self.db.execute("UPDATE download_jobs SET status='pending', error='', updated_at=? WHERE task_id=? AND status='paused'", (now_ts(), task_id))
        if rows:
            self.wake()
        return len(rows)