"""采集服务：作品、评论（含回复/表情/图片资源）、元数据导出与下载任务编排。"""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import mimetypes
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from streamkeeper.core.errors import DownloadError, NotFoundError, PlatformError, StreamKeeperError, UnsupportedUrlError
from streamkeeper.core.models import CommentRecord, WorkRecord, safe_filename
from streamkeeper.db.database import now_ts

logger = logging.getLogger(__name__)

DEFAULT_OPTIONS: dict[str, Any] = {
    "download": True,
    "quality": "best",
    "download_cover": True,
    "download_music": False,
    "include_comments": True,
    "include_replies": True,
    "max_comments": 200,
    "max_replies_per_comment": 50,
    "comment_pages": 20,
    "download_comment_media": True,
    "wait_downloads": True,
    "max_works": 10,
    "reply_concurrency": 2,
    "work_concurrency": 2,
    "resume": True,
    "comment_checkpoint": True,
}


def _ext_from_url(url: str, default: str) -> str:
    try:
        path = urlparse(url).path
        ext = Path(path).suffix.lower()
        if ext and re.fullmatch(r"\.[a-z0-9]{2,5}", ext):
            if ext in {".jpeg", ".jpg", ".png", ".webp", ".heic", ".gif"}:
                return ".jpg" if ext == ".jpeg" else ext
            if ext in {".mp4", ".webm", ".mov", ".m4v", ".ts", ".flv", ".mp3", ".m4a", ".aac", ".wav"}:
                return ext
    except Exception:
        pass
    return default


class CollectService:
    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.settings = runtime.settings
        self.db = runtime.db
        self.bus = runtime.bus

    def options(self, raw: dict[str, Any] | None) -> dict[str, Any]:
        opts = dict(DEFAULT_OPTIONS)
        for k, v in (raw or {}).items():
            if v is not None:
                opts[k] = v
        opts["max_comments"] = max(1, min(int(opts.get("max_comments") or 200), 50000))
        opts["max_replies_per_comment"] = max(0, min(int(opts.get("max_replies_per_comment") or 50), 5000))
        opts["comment_pages"] = max(1, min(int(opts.get("comment_pages") or 20), 2000))
        opts["max_works"] = max(1, min(int(opts.get("max_works") or 10), 500))
        opts["reply_concurrency"] = max(1, min(int(opts.get("reply_concurrency") or 2), 6))
        opts["work_concurrency"] = max(1, min(int(opts.get("work_concurrency") or 2), 6))
        return opts

    async def _check_pause(self, task_id: int | None) -> None:
        if not task_id:
            return
        check = await self.db.get_task(task_id)
        if check and check["status"] in {"paused", "cancelled"}:
            raise asyncio.CancelledError()

    @staticmethod
    def author_dir_name(*, author_id: str = "", author_name: str = "", author_unique_id: str = "") -> str:
        """按作者归档：优先使用「作者昵称_稳定ID」，避免同名冲突，同时保持目录可读。"""
        name = safe_filename(author_name, fallback="", max_len=40) if str(author_name or "").strip() else ""
        stable_raw = str(author_id or author_unique_id or "").strip()
        stable = safe_filename(stable_raw, fallback="", max_len=32) if stable_raw else ""
        if name and stable:
            return name if stable.lower() in name.lower() else f"{name}_{stable}"
        return name or stable or "unknown_author"

    @staticmethod
    def work_folder_name(work_id: str, title: str = "") -> str:
        """作品目录名：文案标题摘要 + 作品 ID，既方便浏览又保证唯一与稳定。"""
        wid = safe_filename(work_id, fallback="work", max_len=80)
        raw_title = str(title or "")
        if raw_title.strip():
            raw_title = re.sub(r"[，。！？、；：,.!?;:#]+", " ", raw_title)
        snippet = safe_filename(raw_title, fallback="", max_len=40) if raw_title.strip() else ""
        return f"{snippet or '无标题'}_{wid}"

    def work_dir(self, platform: str, work_id: str, *, author_id: str = "", author_name: str = "",
                 author_unique_id: str = "", title: str = "") -> Path:
        author_dir = self.author_dir_name(author_id=author_id, author_name=author_name, author_unique_id=author_unique_id)
        return self.settings.media_dir / platform / author_dir / self.work_folder_name(work_id, title)

    def metadata_path(self, platform: str, work_id: str, *, author_id: str = "", author_name: str = "",
                      author_unique_id: str = "", title: str = "") -> Path:
        filename = f"{self.work_folder_name(work_id, title)}.json"
        if author_id or author_name or author_unique_id:
            author_dir = self.author_dir_name(author_id=author_id, author_name=author_name, author_unique_id=author_unique_id)
            return self.settings.metadata_dir / platform / author_dir / filename
        # 兼容未提供作者信息的旧数据路径
        return self.settings.metadata_dir / platform / f"{safe_filename(work_id, fallback='work', max_len=80)}.json"

    def metadata_path_for_work(self, work: dict[str, Any]) -> Path:
        # 元数据目录镜像作品实际落盘目录（兼容旧版平铺、作者分层以及带文案标题的新目录）
        local = str(work.get("local_dir") or "").strip()
        if local:
            try:
                rel = Path(local).resolve().relative_to(self.settings.media_dir.resolve())
                return self.settings.metadata_dir / rel.parent / f"{rel.name}.json"
            except Exception:
                pass
        return self.metadata_path(
            str(work.get("platform") or ""), str(work.get("work_id") or ""),
            author_id=str(work.get("author_id") or ""), author_name=str(work.get("author_name") or ""),
            author_unique_id=str(work.get("author_unique_id") or ""),
            title=str(work.get("desc_text") or work.get("title") or ""),
        )

    async def _resolve_work_dir(self, platform: str, work_id: str, work: dict[str, Any] | None = None) -> Path:
        """已有作品沿用数据库中的 local_dir（兼容旧版平铺目录），新作品使用平台/作者/作品分层目录。"""
        work = work if work is not None else (await self.db.get_work(platform, work_id) or {})
        local = str(work.get("local_dir") or "").strip()
        if local:
            path = Path(local)
            try:
                path.resolve().relative_to(self.settings.media_dir.resolve())
                return path
            except Exception:
                pass
        return self.work_dir(
            platform, work_id, author_id=str(work.get("author_id") or ""),
            author_name=str(work.get("author_name") or ""), author_unique_id=str(work.get("author_unique_id") or ""),
            title=str(work.get("desc_text") or work.get("title") or ""),
        )

    async def log(self, task_id: int | None, message: str, *, level: str = "info", data: dict[str, Any] | None = None) -> None:
        if task_id:
            await self.db.add_task_log(task_id, message, level=level, data=data)
        self.bus.publish("task.log", task_id=task_id, level=level, message=message)

    async def progress(self, task_id: int | None, value: float, **extra: Any) -> None:
        if task_id:
            await self.db.update_task(task_id, progress=round(max(0.0, min(100.0, value)), 1), heartbeat_at=now_ts())
        self.bus.publish("task.progress", task_id=task_id, progress=round(value, 1), **extra)

    # ------------------------------------------------------------------ 任务入口
    async def run_collect_task(self, task: dict[str, Any]) -> dict[str, Any]:
        task_id = int(task["id"])
        payload = task.get("payload") or {}
        opts = self.options(payload.get("options"))
        platform = payload.get("platform") or task.get("platform") or ""
        url = payload.get("url") or ""
        if not url and payload.get("work_id") and payload.get("platform"):
            wid = str(payload["work_id"])
            url = f"https://www.douyin.com/video/{wid}" if payload["platform"] == "douyin" else f"https://www.kuaishou.com/short-video/{wid}"
        if not url:
            raise UnsupportedUrlError("采集任务缺少链接或作品 ID")
        target = await self.rt.registry.resolve(url)
        await self.log(task_id, f"已识别目标：{target.platform} / {target.kind} / {target.target_id}")
        if target.kind == "live":
            # 采集任务解析到直播间时自动转成直播录制任务
            return await self.rt.live_manager.run_from_collect_task(task, target)
        if target.kind == "user":
            return await self._collect_user(task_id, target, opts)
        if target.kind != "work":
            raise UnsupportedUrlError("暂不支持该类型的链接")
        result = await self.collect_work(target.platform, target.target_id, opts, task_id=task_id)
        await self.progress(task_id, 100, status="collecting_done")
        return result

    async def _collect_user(self, task_id: int, target: Any, opts: dict[str, Any]) -> dict[str, Any]:
        adapter = self.rt.registry.get(target.platform)
        await self.log(task_id, f"开始读取账号作品列表：{target.target_id}")
        page = await adapter.fetch_user_posts(target.url or target.target_id)
        author = page.author or {}
        if author:
            await self.db.upsert_author(target.platform, author)
        works = page.items[: int(opts.get("max_works") or 10)]
        if not works:
            raise NotFoundError("该账号当前没有可采集的作品（快手游客态需要 App 分享链接）")
        await self.log(task_id, f"发现 {len(page.items)} 条作品，本次采集前 {len(works)} 条")

        cp_id = f"user:{target.target_id}"
        summary: dict[str, Any] = {"platform": target.platform, "kind": "user", "author": author, "works": [], "failed": []}
        done: set[str] = set()
        if opts.get("resume", True):
            cp = await self.db.get_collect_checkpoint(target.platform, cp_id, "user_batch")
            if cp and not cp.get("complete"):
                done = {str(x) for x in (cp.get("done") or [])}
                summary = cp.get("summary") if isinstance(cp.get("summary"), dict) else summary
                await self.log(task_id, f"发现账号批量采集断点，已完成 {len(done)} 条作品，继续剩余作品")

        concurrency = int(opts.get("work_concurrency") or 2)
        sem = asyncio.Semaphore(concurrency)
        lock = asyncio.Lock()
        job_ids: list[int] = []
        wait_downloads = bool(opts.get("wait_downloads", True))
        todo = [(idx, item) for idx, item in enumerate(works) if str(item.work_id) not in done]
        completed_this_run = 0

        async def run_one(idx: int, item: Any) -> None:
            nonlocal completed_this_run
            async with sem:
                await self._check_pause(task_id)
                try:
                    res = await self.collect_work(
                        target.platform, item.work_id, {**opts, "source": "user_batch", "wait_downloads": False},
                        task_id=task_id, quiet=True,
                    )
                    entry = {"work_id": item.work_id, **{k: res.get(k) for k in ("title", "downloads", "comments_count")}}
                    if res.get("job_ids"):
                        job_ids.extend(int(x) for x in res["job_ids"])
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    entry = None
                    async with lock:
                        summary["failed"].append({"work_id": item.work_id, "error": str(exc)[:200]})
                    await self.log(task_id, f"作品 {item.work_id} 采集失败：{exc}", level="warn")
                async with lock:
                    if entry is not None:
                        summary["works"].append(entry)
                    done.add(str(item.work_id))
                    completed_this_run += 1
                    await self.db.save_collect_checkpoint(target.platform, cp_id, "user_batch", {
                        "done": sorted(done), "summary": summary, "complete": False,
                    })
                    await self.progress(task_id, 5 + (len(done) / max(1, len(works))) * 80,
                                        current_work=item.work_id, index=len(done), total=len(works))
                    await self.log(task_id, f"批量进度 {len(done)}/{len(works)}：{item.work_id} 已处理")

        tasks = [asyncio.create_task(run_one(idx, item)) for idx, item in todo]
        try:
            if tasks:
                await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self.db.save_collect_checkpoint(target.platform, cp_id, "user_batch", {
                "done": sorted(done), "summary": summary, "complete": False,
            })
            raise

        job_ids = list(dict.fromkeys(job_ids))
        if job_ids and wait_downloads:
            await self.log(task_id, f"批量采集已入队 {len(job_ids)} 个下载任务，等待下载/续传完成")
            dl = await self.rt.downloader.wait_jobs(job_ids, task_id=task_id)
            summary["downloads"] = dl
            await self.log(task_id, f"批量下载结束：完成 {dl.get('completed', 0)}，失败 {dl.get('failed', 0)}，暂停 {dl.get('paused', 0)}")
        elif job_ids:
            summary["downloads"] = {"completed": 0, "failed": 0, "paused": 0, "jobs": [{"id": i, "status": "pending"} for i in job_ids]}
        summary["job_ids"] = job_ids
        await self.db.delete_collect_checkpoint(target.platform, cp_id, "user_batch")
        await self.progress(task_id, 100, stage="user_batch_done")
        return summary

    # ------------------------------------------------------------------ 作品
    async def collect_work(
        self, platform: str, work_id: str, options: dict[str, Any] | None = None, *, task_id: int | None = None,
        source: str = "single", progress_base: float = 5.0, progress_span: float = 85.0, quiet: bool = False,
    ) -> dict[str, Any]:
        opts = self.options(options)
        adapter = self.rt.registry.get(platform)
        await self.progress(task_id, progress_base + progress_span * 0.05, stage="fetch_work")
        if not quiet:
            await self.log(task_id, f"正在获取作品详情：{platform}/{work_id}")
        record = await adapter.fetch_work(type("T", (), {"platform": platform, "kind": "work", "target_id": work_id, "url": "", "extra": {}})())
        # 规范化作品 ID：快手短链 ID 与真实 photoId 不同，后续入库/评论/下载/元数据统一使用平台真实 ID
        work_id = str(record.work_id or work_id)
        existing = await self.db.get_work(platform, work_id)
        work_dict = record.as_dict()
        pk = await self.db.upsert_work(work_dict, source=opts.get("source") or source)
        if existing and str(existing.get("local_dir") or "").strip():
            work_dir = await self._resolve_work_dir(platform, work_id, existing)
        else:
            work_dir = self.work_dir(
                platform, work_id, author_id=record.author_id, author_name=record.author_name,
                author_unique_id=record.author_unique_id, title=record.desc,
            )
        work_dir.mkdir(parents=True, exist_ok=True)
        await self.db.update_work(platform, work_id, local_dir=str(work_dir))
        await self.progress(task_id, progress_base + progress_span * 0.18, stage="work_saved", work_id=work_id)
        if not quiet:
            await self.log(task_id, f"作品已入库：{record.desc[:50] or work_id}（{record.work_type}，{record.author_name}）")
        self.bus.publish("work.collected", task_id=task_id, platform=platform, work_id=work_id, work_type=record.work_type,
                         title=(record.desc or "")[:60], author_name=record.author_name, pk=pk)

        job_ids: list[int] = []
        comments_summary: dict[str, Any] = {"count": 0, "status": "skipped"}
        if opts.get("include_comments", True):
            await self.progress(task_id, progress_base + progress_span * 0.25, stage="collect_comments")
            try:
                comments_summary = await self.collect_comments(platform, work_id, opts, task_id=task_id,
                                                                enqueue_media=bool(opts.get("download") and opts.get("download_comment_media", True)),
                                                                quiet=quiet)
                job_ids.extend(comments_summary.pop("_job_ids", []))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await self.db.update_work(platform, work_id, comments_status="failed")
                comments_summary = {"count": 0, "status": "failed", "error": str(exc)[:300]}
                await self.log(task_id, f"评论采集失败：{exc}", level="warn")
                if not opts.get("skip_comment_errors"):
                    raise
        await self.progress(task_id, progress_base + progress_span * 0.48, stage="queue_downloads")
        if opts.get("download", True):
            job_ids.extend(await self._enqueue_work_downloads(platform, work_id, record, opts, task_id=task_id))
        job_ids = list(dict.fromkeys(job_ids))
        download_summary: dict[str, Any] = {"completed": 0, "failed": 0, "paused": 0, "cancelled": 0, "jobs": []}
        if job_ids and opts.get("wait_downloads", True):
            await self.log(task_id, f"已创建 {len(job_ids)} 个下载任务，开始下载/续传")
            download_summary = await self.rt.downloader.wait_jobs(job_ids, task_id=task_id)
            await self.log(task_id, f"下载阶段结束：完成 {download_summary['completed']}，失败 {download_summary['failed']}，暂停 {download_summary['paused']}")
        elif job_ids:
            download_summary = {"completed": 0, "failed": 0, "paused": 0, "cancelled": 0, "jobs": [{"id": i, "status": "pending"} for i in job_ids]}
        await self.export_work_metadata(platform, work_id)
        await self.progress(task_id, progress_base + progress_span, stage="work_done", work_id=work_id)
        result = {
            "platform": platform, "work_id": work_id, "pk": pk, "work_type": record.work_type,
            "title": (record.desc or "")[:80], "author_name": record.author_name,
            "media_dir": str(work_dir), "comments_count": comments_summary.get("count", 0),
            "comments": comments_summary, "downloads": download_summary, "job_ids": job_ids,
        }
        if download_summary.get("failed"):
            raise DownloadError(f"{download_summary['failed']} 个文件下载失败，可在下载列表中续传或重试",
                                detail={"result": result})
        if comments_summary.get("status") == "failed" and opts.get("skip_comment_errors"):
            result["partial"] = True
        return result

    async def _enqueue_work_downloads(self, platform: str, work_id: str, record: WorkRecord, opts: dict[str, Any], *, task_id: int | None = None) -> list[int]:
        adapter = self.rt.registry.get(platform)
        work_dir = await self._resolve_work_dir(platform, work_id)
        media = record.media or {}
        jobs: list[int] = []
        if record.work_type == "video":
            qualities = media.get("qualities") or []
            if qualities:
                class _Q:
                    def __init__(self, d: dict[str, Any]):
                        self.__dict__.update(d)
                qobjs = [_Q(q) for q in qualities if isinstance(q, dict) and q.get("url")]
                chosen = adapter.quality_plan(qobjs, str(opts.get("quality") or "best"))
                if chosen is not None:
                    try:
                        ext = _ext_from_url(chosen.url, ".mp4")
                        quality = getattr(chosen, "quality", "origin") or "origin"
                        label = getattr(chosen, "label", quality)
                        target = work_dir / f"{safe_filename(work_id)}_{safe_filename(quality, max_len=20)}{ext}"
                        headers = dict(getattr(chosen, "headers", {}) or {})
                        jid = await self.rt.downloader.enqueue(
                            platform=platform, source_url=chosen.url, target_path=str(target), work_id=work_id,
                            asset_type="video", quality=quality, label=label, task_id=task_id, priority=8, headers=headers,
                        )
                        jobs.append(jid)
                    except Exception as exc:
                        await self.log(task_id, f"创建视频下载任务失败：{exc}", level="warn")
        for img in media.get("images") or []:
            if not isinstance(img, dict) or not img.get("url"):
                continue
            idx = int(img.get("index") or 0)
            ext = _ext_from_url(str(img["url"]), ".jpg")
            target = work_dir / "images" / f"{idx + 1:02d}{ext}"
            jid = await self.rt.downloader.enqueue(
                platform=platform, source_url=str(img["url"]), target_path=str(target), work_id=work_id,
                asset_type="image", quality="origin", label=f"图 {idx + 1}", task_id=task_id, priority=6,
            )
            jobs.append(jid)
        if opts.get("download_cover", True) and record.cover_url:
            cover_target = work_dir / "cover.jpg"
            # 图文作品首图与封面相同时不重复下封面
            if not (media.get("images") and str((media["images"][0] or {}).get("url")) == record.cover_url):
                jobs.append(await self.rt.downloader.enqueue(
                    platform=platform, source_url=record.cover_url, target_path=str(cover_target), work_id=work_id,
                    asset_type="cover", quality="origin", label="封面", task_id=task_id, priority=3,
                ))
        if opts.get("download_music"):
            music = media.get("music") or {}
            if music.get("url"):
                ext = _ext_from_url(str(music["url"]), ".mp3")
                jobs.append(await self.rt.downloader.enqueue(
                    platform=platform, source_url=str(music["url"]), target_path=str(work_dir / f"music{ext}"),
                    work_id=work_id, asset_type="music", quality="origin", label="背景音乐", task_id=task_id, priority=2,
                ))
        return jobs

    # ------------------------------------------------------------------ 评论
    async def collect_comments(
        self, platform: str, work_id: str, options: dict[str, Any] | None = None, *, task_id: int | None = None,
        enqueue_media: bool = True, quiet: bool = False,
    ) -> dict[str, Any]:
        opts = self.options(options)
        adapter = self.rt.registry.get(platform)
        await self.db.update_work(platform, work_id, comments_status="collecting")
        max_comments = int(opts.get("max_comments") or 200)
        max_replies = int(opts.get("max_replies_per_comment") or 50)
        max_pages = int(opts.get("comment_pages") or 20)
        include_replies = bool(opts.get("include_replies", True))
        reply_concurrency = int(opts.get("reply_concurrency") or 2)
        cp_enabled = bool(opts.get("comment_checkpoint", True))
        media_jobs: list[int] = []
        seen_roots: set[str] = set()
        seen_order: list[str] = []
        seen_count = 0
        cursor = ""
        page_num = 0
        total_saved = 0
        reported_total = 0
        failed = False
        incomplete_replies = 0
        reply_limit_hit = False
        roots_truncated = False
        roots_exhausted = False
        pending_map: dict[str, dict[str, Any]] = {}
        reply_progress: dict[str, dict[str, Any]] = {}
        cp_lock = asyncio.Lock()

        if cp_enabled and opts.get("resume", True):
            cp = await self.db.get_collect_checkpoint(platform, work_id, "comments")
            if cp and not cp.get("complete"):
                cursor = str(cp.get("cursor") or "")
                page_num = int(cp.get("page_num") or 0)
                recent = [str(x) for x in (cp.get("seen") or []) if x]
                seen_roots = set(recent)
                seen_order = list(recent)
                seen_count = int(cp.get("seen_count") or len(seen_roots))
                total_saved = int(cp.get("total_saved") or 0)
                reported_total = int(cp.get("reported_total") or 0)
                pending_map = {str(k): dict(v) for k, v in (cp.get("pending") or {}).items() if isinstance(v, dict)}
                reply_progress = {str(k): dict(v) for k, v in (cp.get("reply_progress") or {}).items() if isinstance(v, dict)}
                roots_exhausted = bool(cp.get("roots_exhausted"))
                await self.log(task_id, f"发现评论采集断点：已记录一级评论 {seen_count} 条、待续回复 {len(pending_map)} 个，继续采集")

        async def save_cp(*, complete: bool = False) -> None:
            if not cp_enabled:
                return
            async with cp_lock:
                if complete and not pending_map:
                    await self.db.delete_collect_checkpoint(platform, work_id, "comments")
                    return
                state = {
                    "cursor": cursor, "page_num": page_num, "seen": seen_order[-1500:],
                    "seen_count": seen_count, "total_saved": total_saved, "reported_total": reported_total,
                    "roots_exhausted": roots_exhausted,
                    "pending": pending_map,
                    "reply_progress": {rid: reply_progress[rid] for rid in pending_map if rid in reply_progress},
                    "complete": False,
                }
                await self.db.save_collect_checkpoint(platform, work_id, "comments", state)

        last_hb = 0.0

        async def touch_task() -> None:
            """大体量评论/回复采集期间定期刷新任务心跳，避免长任务被看门狗误回收。"""
            nonlocal last_hb
            if not task_id:
                return
            now_m = time.monotonic()
            if now_m - last_hb >= 5.0:
                last_hb = now_m
                await self.db.update_task(int(task_id), heartbeat_at=now_ts())

        async def fetch_root_replies(info: dict[str, Any]) -> None:
            nonlocal failed, total_saved, incomplete_replies, reply_limit_hit
            rid = str(info.get("comment_id") or "")
            reply_count = int(info.get("reply_count") or 0)
            if not rid:
                return
            if reply_count <= 0:
                pending_map.pop(rid, None)
                return
            limit = min(max_replies, reply_count)
            prog = reply_progress.get(rid) or {}
            r_cursor = str(prog.get("cursor") or "")
            got = int(prog.get("got") or 0)
            finished = False
            rp_pages = 0
            while got < limit and rp_pages < 200 and not finished:
                rp_pages += 1
                await self._check_pause(task_id)
                await touch_task()
                try:
                    rp = await adapter.fetch_comment_page(work_id, r_cursor, root_comment_id=rid)
                except asyncio.CancelledError:
                    raise
                except StreamKeeperError as exc:
                    failed = True
                    await self.log(task_id, f"评论 {rid} 回复拉取失败（保留断点，稍后可续传）：{exc}", level="warn")
                    return
                except Exception as exc:
                    failed = True
                    await self.log(task_id, f"评论 {rid} 回复拉取异常（保留断点）：{exc.__class__.__name__}: {exc}", level="warn")
                    return
                replies = [r for r in (rp.items or []) if getattr(r, "comment_id", "")]
                if not replies:
                    finished = True
                    break
                need = limit - got
                if len(replies) > need:
                    replies = replies[:need]
                for r in replies:
                    r.level = 2
                    r.root_id = rid
                    if not r.parent_id:
                        r.parent_id = rid
                saved = await self.db.upsert_comments(platform, work_id, [r.as_dict() for r in replies])
                total_saved += saved
                if enqueue_media:
                    media_jobs.extend(await self._enqueue_comment_media(platform, work_id, replies, task_id=task_id))
                got += len(replies)
                next_cursor = r_cursor
                if got >= limit:
                    finished = True
                elif not rp.has_more or not rp.next_cursor or rp.next_cursor == r_cursor:
                    finished = True
                else:
                    next_cursor = rp.next_cursor
                # 先推进游标再落盘，断点恢复时不会重复拉取同一页导致 got 虚高
                r_cursor = next_cursor
                reply_progress[rid] = {"cursor": next_cursor, "got": got}
                await save_cp()
            shortfall = got < reply_count
            if shortfall and reply_count > max_replies and got >= max_replies:
                # 用户配置的回复上限截断：记录为部分采集，但不再挂起该根评论
                reply_limit_hit = True
                pending_map.pop(rid, None)
                reply_progress.pop(rid, None)
                if not quiet:
                    await self.log(task_id, f"  └ 评论 {rid} 二级回复已达上限 {got}/{reply_count}")
            elif shortfall:
                # 平台声明有多条回复但接口已明确结束（可能已删除/隐藏）：记录不足并结束该根评论，避免同轮/断点无限重试
                incomplete_replies += 1
                pending_map.pop(rid, None)
                reply_progress.pop(rid, None)
                if not quiet:
                    await self.log(task_id, f"  └ 评论 {rid} 二级回复不足 {got}/{reply_count}（平台已无更多返回，标记部分采集）", level="warn")
            elif finished or got >= limit:
                pending_map.pop(rid, None)
                reply_progress.pop(rid, None)
                if not quiet:
                    await self.log(task_id, f"  └ 评论 {rid} 二级回复已完成 {got}/{reply_count}")
            await save_cp()

        async def process_pending() -> None:
            if not pending_map:
                return
            items = list(pending_map.values())
            sem = asyncio.Semaphore(reply_concurrency)
            async def worker(info: dict[str, Any]) -> None:
                async with sem:
                    await fetch_root_replies(info)
            tasks = [asyncio.create_task(worker(info)) for info in items]
            try:
                await asyncio.gather(*tasks)
            except asyncio.CancelledError:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise
            except Exception as exc:
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise PlatformError(f"评论回复采集异常：{exc.__class__.__name__}: {exc}", retryable=True) from exc

        try:
            if pending_map:
                await process_pending()
            dup_pages = 0
            while not roots_exhausted and page_num < max_pages and seen_count < max_comments:
                page_num += 1
                await self._check_pause(task_id)
                await touch_task()
                page = await adapter.fetch_comment_page(work_id, cursor)
                reported_total = max(reported_total, int(page.total or 0))
                roots = [c for c in (page.items or []) if c.level == 1]
                if not roots:
                    roots_exhausted = True
                    await save_cp()
                    break
                fresh = [c for c in roots if c.comment_id not in seen_roots]
                if not fresh:
                    # 游标偶发重复返回已见页：若平台仍给出新的后续游标则跳过去重，否则视为走完，避免死循环或漏页
                    if page.has_more and page.next_cursor and page.next_cursor != cursor and dup_pages < 3:
                        dup_pages += 1
                        cursor = page.next_cursor
                        await save_cp()
                        continue
                    roots_exhausted = True
                    await save_cp()
                    break
                dup_pages = 0
                room_left = max(0, max_comments - seen_count)
                page_cut = len(fresh) > room_left
                if page_cut:
                    roots_truncated = True
                batch = fresh[:room_left]
                if not batch:
                    roots_truncated = True
                    await save_cp()
                    break
                total_saved += await self.db.upsert_comments(platform, work_id, [c.as_dict() for c in batch])
                if enqueue_media:
                    media_jobs.extend(await self._enqueue_comment_media(platform, work_id, batch, task_id=task_id))
                for c in batch:
                    seen_roots.add(c.comment_id)
                    seen_order.append(c.comment_id)
                    seen_count += 1
                if include_replies and max_replies > 0:
                    for c in batch:
                        if c.reply_count > 0 and c.comment_id not in pending_map:
                            pending_map[c.comment_id] = {"comment_id": c.comment_id, "reply_count": int(c.reply_count or 0)}
                # 在进入耗时的回复采集前，先把下一页游标/本页已见根评论/结束标记持久化，保证中断后续采不漏页。
                # 若本页只装下了部分根评论（max_comments 截断），游标必须停留在本页，调大上限续采时才能取回本页剩余根评论。
                if page_cut:
                    pass
                elif page.has_more and page.next_cursor and page.next_cursor != cursor:
                    cursor = page.next_cursor
                else:
                    roots_exhausted = True
                await save_cp()
                if not quiet:
                    await self.log(task_id, f"评论第 {page_num} 页：一级评论 {len(batch)} 条（累计 {seen_count}/{reported_total or '?'}，待处理回复根评论 {len(pending_map)}）")
                if pending_map:
                    await process_pending()
            if not roots_exhausted and (page_num >= max_pages or seen_count >= max_comments):
                roots_truncated = True
        except asyncio.CancelledError:
            await save_cp()
            raise
        except Exception:
            await save_cp()
            raise

        if total_saved == 0 and seen_count == 0 and reported_total > 0:
            status = "failed"
            await self.db.update_work(platform, work_id, comments_status=status)
            await save_cp()
            raise PlatformError("评论接口未返回可解析的数据，可能触发平台风控或页面改版", code="COMMENTS_EMPTY")
        # 以数据库实际唯一评论数为准，避免 upsert 重复 ID 导致计数虚高
        total_saved = int(await self.db.scalar(
            "SELECT COUNT(*) FROM comments WHERE platform=? AND work_id=?", (platform, work_id), default=0) or 0)
        partial_reasons: list[str] = []
        if pending_map:
            partial_reasons.append(f"待续回复 {len(pending_map)} 个")
        if failed:
            partial_reasons.append("部分回复拉取失败")
        if roots_truncated:
            partial_reasons.append("一级评论达到页数/数量上限")
        if reply_limit_hit:
            partial_reasons.append("部分回复达到单根回复上限")
        if incomplete_replies:
            partial_reasons.append(f"{incomplete_replies} 个根评论回复返回不足")
        if not roots_exhausted and not roots_truncated:
            partial_reasons.append("一级评论分页未确认走完")
        # 平台 total 在抖音等平台包含二级回复，不能直接与一级评论数比较；以分页是否走完为准
        if partial_reasons:
            status = "partial"
            await self.db.update_work(platform, work_id, comments_status=status)
            # 只有存在可续采状态（待续回复/失败/分页未走完）时才保留断点；纯粹的回复数量不足属于平台侧终态
            resumable = bool(pending_map or failed or roots_truncated or not roots_exhausted)
            await save_cp(complete=not resumable)
            if not quiet:
                await self.log(task_id, f"评论部分完成：一级 {seen_count} 条，入库 {total_saved} 条（{ '；'.join(partial_reasons) }）", level="warn")
        else:
            status = "completed"
            await self.db.update_work(platform, work_id, comments_status=status)
            await save_cp(complete=True)
            if not quiet:
                await self.log(task_id, f"评论采集完成：一级 {seen_count} 条，入库 {total_saved} 条（平台标记总数 {reported_total}）")
        self.bus.publish("comments.collected", task_id=task_id, platform=platform, work_id=work_id,
                         roots=seen_count, saved=total_saved, total=reported_total, status=status)
        return {"count": total_saved, "roots": seen_count, "total": reported_total, "status": status,
                "partial_reasons": partial_reasons, "incomplete_replies": incomplete_replies,
                "truncated": bool(roots_truncated or reply_limit_hit), "_job_ids": media_jobs}

    async def _enqueue_comment_media(self, platform: str, work_id: str, comments: list[CommentRecord], *, task_id: int | None = None) -> list[int]:
        jobs: list[int] = []
        base_dir = (await self._resolve_work_dir(platform, work_id)) / "comments"
        for c in comments:
            for idx, img in enumerate(c.images or []):
                url = str((img or {}).get("url") or "") if isinstance(img, dict) else str(img)
                if not url:
                    continue
                ext = _ext_from_url(url, ".jpg")
                target = base_dir / f"{safe_filename(c.comment_id, max_len=40)}_{idx + 1}{ext}"
                jobs.append(await self.rt.downloader.enqueue(
                    platform=platform, source_url=url, target_path=str(target), work_id=work_id, comment_id=c.comment_id,
                    asset_type="comment_image", quality=f"img{idx + 1}", label="评论图片", task_id=task_id, priority=2,
                ))
            if c.sticker_url:
                ext = _ext_from_url(c.sticker_url, ".gif")
                target = base_dir / f"{safe_filename(c.comment_id, max_len=40)}_sticker{ext}"
                jobs.append(await self.rt.downloader.enqueue(
                    platform=platform, source_url=c.sticker_url, target_path=str(target), work_id=work_id, comment_id=c.comment_id,
                    asset_type="sticker", quality="sticker", label="评论表情/贴纸", task_id=task_id, priority=2,
                ))
        return jobs

    # ------------------------------------------------------------------ 导出
    async def export_work_metadata(self, platform: str, work_id: str) -> Path:
        work = await self.db.get_work(platform, work_id)
        if not work:
            raise NotFoundError("作品尚未入库")
        comments = await self.db.list_all_comments(platform, work_id)
        trees: dict[str, list[dict[str, Any]]] = {}
        roots = [c for c in comments if c["level"] == 1]
        for c in comments:
            if c["level"] == 2:
                trees.setdefault(c["root_id"], []).append(c)
        payload = {
            "exported_at": now_ts(), "work": work,
            "comments": [dict(c, replies=trees.get(c["comment_id"], [])) for c in roots],
            "stats": {"comments_total": len(comments), "roots": len(roots), "replies": len(comments) - len(roots)},
        }
        path = self.metadata_path_for_work(work)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
        return path

    async def export_comments_csv(self, platform: str, work_id: str) -> Path:
        comments = await self.db.list_all_comments(platform, work_id)
        path = self.settings.exports_dir / f"{platform}_{safe_filename(work_id)}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        columns = ["comment_id", "root_id", "parent_id", "level", "user_id", "user_name", "text", "emoji", "sticker_url",
                   "images", "like_count", "reply_count", "ip_label", "is_author", "create_time"]
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for c in comments:
                writer.writerow([
                    c["comment_id"], c["root_id"], c["parent_id"], c["level"], c["user_id"], c["user_name"], c["text"],
                    " ".join(c.get("emoji") or []), c.get("sticker_url") or "",
                    " ".join(str((i or {}).get("url") or "") for i in (c.get("images") or [])),
                    c["like_count"], c["reply_count"], c["ip_label"], "1" if c["is_author"] else "0", c["create_time"],
                ])
        return path