"""FastAPI 应用：REST API、SSE 实时事件与静态前端托管。"""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from streamkeeper.config import Settings, get_settings
from streamkeeper.core.auth import COOKIE_NAME, DEFAULT_PASSWORD
from streamkeeper.core.errors import StreamKeeperError, UnsupportedUrlError
from streamkeeper.db.database import now_ts
from streamkeeper.services.runtime import Runtime

logger = logging.getLogger(__name__)
APP_VERSION = "1.0.0"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class LoginBody(BaseModel):
    password: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


class ParseBody(BaseModel):
    url: str


class CollectBody(BaseModel):
    url: str | None = None
    urls: list[str] | None = None
    platform: str | None = None
    work_id: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)
    priority: int = 5


class ActionBody(BaseModel):
    action: str


class LiveStartBody(BaseModel):
    url: str | None = None
    platform: str | None = None
    room_key: str | None = None
    quality: str = "best"
    record: bool = True
    danmaku: bool = True
    danmaku_categories: list[str] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)


class SubscriptionBody(BaseModel):
    url: str
    interval_sec: int = 900
    options: dict[str, Any] = Field(default_factory=dict)


class SubscriptionPatch(BaseModel):
    enabled: bool | None = None
    interval_sec: int | None = None
    options: dict[str, Any] | None = None


class IdentityBody(BaseModel):
    platform: str
    kind: str = "login"
    cookie: str
    label: str | None = None


class StorageSyncBody(BaseModel):
    only_missing: bool = True
    paths: list[str] | None = None


class StorageRestoreBody(BaseModel):
    remote_path: str


class CommentsBody(BaseModel):
    options: dict[str, Any] = Field(default_factory=dict)


def _clean_work(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return row
    row = dict(row)
    row.pop("raw", None)
    return row


def create_app(settings: Settings | None = None, runtime: Runtime | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rt = runtime
        if rt is None:
            rt = await Runtime.create(settings)
        app.state.rt = rt
        app.state.live_discover_cache = {}
        try:
            yield
        finally:
            if runtime is None:
                await rt.close()

    app = FastAPI(title=settings.app_name, version=APP_VERSION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"],
    )

    def rt_of(request: Request) -> Runtime:
        return request.app.state.rt

    @app.exception_handler(StreamKeeperError)
    async def _domain_error(_: Request, exc: StreamKeeperError):
        return JSONResponse(status_code=exc.http_status, content={
            "error": {"code": exc.code, "message": exc.message, "detail": exc.detail or {}},
        })

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": "HTTP_ERROR", "message": str(detail)}})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        logger.exception("未处理异常：%s", exc)
        return JSONResponse(status_code=500, content={"error": {"code": "INTERNAL_ERROR", "message": f"服务器内部错误：{exc.__class__.__name__}"}})

    PUBLIC_API_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout"}

    @app.middleware("http")
    async def auth_guard(request: Request, call_next):
        path = request.url.path
        if not settings.auth_enabled or not path.startswith("/api/") or path in PUBLIC_API_PATHS:
            return await call_next(request)
        rt = getattr(request.app.state, "rt", None)
        auth = getattr(rt, "auth", None) if rt is not None else None
        if auth is not None and auth.is_authenticated(request.cookies.get(COOKIE_NAME)):
            return await call_next(request)
        return JSONResponse(status_code=401, content={
            "error": {"code": "AUTH_REQUIRED", "message": "访问受密码保护，请先登录"}
        }, headers={"Cache-Control": "no-store"})

    @app.get("/api/system/status")
    async def system_status(request: Request):
        return await rt_of(request).system_status()

    # ------------------------------------------------------------------ 认证
    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        rt = rt_of(request)
        auth = rt.auth
        return {**auth.status(), "authenticated": auth.is_authenticated(request.cookies.get(COOKIE_NAME))}

    @app.post("/api/auth/login")
    async def auth_login(body: LoginBody, request: Request):
        rt = rt_of(request)
        auth = rt.auth
        ip = request.client.host if request.client else ""
        ok, code, locked = await auth.login(body.password, ip=ip)
        if not ok:
            locked_out = code == "AUTH_LOCKED" or locked > 0
            status_code = 429 if locked_out else 401
            message = (f"尝试次数过多，请 {max(1, int(locked))} 秒后再试" if locked_out else "访问密码不正确")
            err_code = "AUTH_LOCKED" if locked_out else code
            headers = {"Retry-After": str(max(1, int(locked)))} if locked > 0 else {}
            return JSONResponse(status_code=status_code, content={"error": {"code": err_code, "message": message, "detail": {"lock_seconds": int(locked)}}}, headers=headers)
        token = auth.issue_token()
        resp = JSONResponse({"ok": True, "status": auth.status()})
        resp.set_cookie(
            COOKIE_NAME, token, max_age=int(getattr(settings, "auth_session_days", 7)) * 86400,
            httponly=True, secure=bool(getattr(settings, "auth_cookie_secure", False)), samesite="lax", path="/",
        )
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request):
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE_NAME, path="/")
        return resp

    @app.post("/api/auth/password")
    async def auth_change_password(body: PasswordBody, request: Request):
        rt = rt_of(request)
        auth = rt.auth
        ok, message = await auth.change_password(body.current_password, body.new_password)
        if not ok:
            raise StreamKeeperError(message, code="BAD_PASSWORD", http_status=400)
        token = auth.issue_token()
        resp = JSONResponse({"ok": True, "status": auth.status()})
        resp.set_cookie(
            COOKIE_NAME, token, max_age=int(getattr(settings, "auth_session_days", 7)) * 86400,
            httponly=True, secure=bool(getattr(settings, "auth_cookie_secure", False)), samesite="lax", path="/",
        )
        return resp

    # ------------------------------------------------------------------ 基础
    @app.get("/api/health")
    async def health(request: Request):
        rt = rt_of(request)
        hf = await rt.storage.status()
        return {
            "ok": True, "app": settings.app_name, "version": APP_VERSION, "time": now_ts(),
            "platforms": rt.registry.list_platforms(), "limits": rt.limiter.snapshot(),
            "ffmpeg": shutil.which(settings.ffmpeg_bin) or "",
            "hf": hf, "cookie_mode": settings.cookie_mode, "data_dir": str(settings.data_dir),
            "playwright": _has_playwright(), "auth_enabled": settings.auth_enabled,
        }

    def _has_playwright() -> bool:
        try:
            import playwright  # noqa: F401
            return True
        except Exception:
            return False

    @app.get("/api/overview")
    async def overview(request: Request):
        rt = rt_of(request)
        data = await rt.db.overview()
        data["live_sessions"] = await rt.db.list_live_sessions(active_only=True, limit=8)
        data["recent_tasks"] = await rt.db.list_tasks(limit=8)
        data["recent_works"], _ = await rt.db.list_works(limit=8, order="collected_at DESC")
        data["recent_works"] = [_clean_work(w) for w in data["recent_works"]]
        data["risk_events"] = await rt.db.list_risk_events(limit=6)
        data["limits"] = rt.limiter.snapshot()
        data["storage_status"] = await rt.storage.status()
        return data

    @app.get("/api/events")
    async def events(request: Request):
        rt = rt_of(request)

        async def gen():
            q = rt.bus.subscribe()
            try:
                yield "retry: 3000\n\n"
                for ev in rt.bus.recent(15):
                    yield f"event: {ev.get('event', 'message')}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield f"event: {ev.get('event', 'message')}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            except asyncio.CancelledError:
                pass
            finally:
                rt.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no",
        })

    # ------------------------------------------------------------------ 解析与采集
    @app.post("/api/parse")
    async def parse_url(body: ParseBody, request: Request):
        rt = rt_of(request)
        target = await rt.registry.resolve(body.url)
        return {"target": target.as_dict()}

    async def _schedule_target(rt: Runtime, url: str, options: dict[str, Any], priority: int = 5) -> dict[str, Any]:
        target = await rt.registry.resolve(url)
        if target.kind == "live":
            payload = {
                "platform": target.platform, "room_key": target.target_id, "url": target.url or url,
                "quality": options.get("quality") or "best", "record": options.get("record", True),
                "danmaku": options.get("danmaku", True),
                "danmaku_categories": options.get("danmaku_categories") or [], "options": options,
            }
            title = f"直播录制 · {target.platform} · {target.target_id}"
            task_id = await rt.new_task("live_record", title, platform=target.platform, payload=payload, priority=priority)
        else:
            payload = {"url": target.url or url, "options": options}
            label = "账号批量采集" if target.kind == "user" else "采集"
            title = f"{label} · {target.platform} · {target.target_id}"
            task_id = await rt.new_task("collect", title, platform=target.platform, payload=payload, priority=priority)
        task = await rt.db.get_task(task_id)
        return {"task_id": task_id, "target": target.as_dict(), "task": task}

    @app.post("/api/collect")
    async def collect(body: CollectBody, request: Request):
        rt = rt_of(request)
        urls: list[str] = []
        if body.urls:
            urls.extend([u.strip() for u in body.urls if u and u.strip()])
        if body.url:
            urls.insert(0, body.url.strip())
        if not urls and body.platform and body.work_id:
            prefix = "https://www.douyin.com/video/" if body.platform == "douyin" else "https://www.kuaishou.com/short-video/"
            urls.append(prefix + str(body.work_id))
        urls = list(dict.fromkeys(urls))
        if not urls:
            raise StreamKeeperError("请输入至少一个链接或作品 ID", code="BAD_INPUT")
        if len(urls) > 100:
            raise StreamKeeperError("单次批量最多 100 个链接", code="BAD_INPUT")
        items: list[dict[str, Any]] = []
        if len(urls) == 1:
            try:
                res = await _schedule_target(rt, urls[0], body.options, body.priority)
                return res
            except StreamKeeperError as exc:
                return JSONResponse(status_code=exc.http_status, content={"error": {"code": exc.code, "message": exc.message, "detail": exc.detail or {}}})
        for u in urls:
            try:
                res = await _schedule_target(rt, u, body.options, body.priority)
                items.append({"url": u, "ok": True, **res})
            except Exception as exc:
                items.append({"url": u, "ok": False, "error": {"code": getattr(exc, "code", "ERROR"), "message": getattr(exc, "message", str(exc))}})
        return {"items": items, "task_ids": [x["task_id"] for x in items if x.get("task_id")],
                "created": sum(1 for x in items if x["ok"]), "failed": sum(1 for x in items if not x["ok"])}

    # ------------------------------------------------------------------ 任务
    @app.get("/api/tasks")
    async def list_tasks(request: Request, status: str | None = None, type: str | None = None,
                         limit: int = Query(30, ge=1, le=200), offset: int = Query(0, ge=0)):
        rt = rt_of(request)
        rows = await rt.db.list_tasks(status=status, type_=type, limit=limit, offset=offset)
        return {"items": rows, "limit": limit, "offset": offset}

    @app.get("/api/tasks/{task_id}")
    async def task_detail(task_id: int, request: Request):
        rt = rt_of(request)
        task = await rt.db.get_task(task_id)
        if not task:
            raise HTTPException(404, "任务不存在")
        logs = await rt.db.list_task_logs(task_id, limit=120)
        downloads = await rt.db.list_downloads(task_id=task_id, limit=200)
        for d in downloads:
            d.pop("headers", None)
        sessions = [s for s in await rt.db.list_live_sessions(limit=50) if s.get("task_id") == task_id]
        return {"task": task, "logs": logs, "downloads": downloads, "download_summary": await rt.db.download_summary(task_id),
                "live_sessions": sessions}

    @app.post("/api/tasks/{task_id}/action")
    async def task_action(task_id: int, body: ActionBody, request: Request):
        rt = rt_of(request)
        task = await rt.engine.request_action(task_id, body.action)
        if not task:
            raise HTTPException(404, "任务不存在")
        return {"task": task}

    # ------------------------------------------------------------------ 作品
    @app.get("/api/works")
    async def works(request: Request, platform: str | None = None, work_type: str | None = None, search: str | None = None,
                    download_status: str | None = None, order: str = "updated_at DESC",
                    limit: int = Query(24, ge=1, le=100), offset: int = Query(0, ge=0)):
        rt = rt_of(request)
        rows, total = await rt.db.list_works(platform=platform, work_type=work_type, search=search,
                                             download_status=download_status, limit=limit, offset=offset, order=order)
        return {"items": [_clean_work(w) for w in rows], "total": total, "limit": limit, "offset": offset}

    @app.get("/api/works/{platform}/{work_id}")
    async def work_detail(platform: str, work_id: str, request: Request):
        rt = rt_of(request)
        work = await rt.db.get_work(platform, work_id)
        if not work:
            raise HTTPException(404, "作品不存在或尚未采集")
        assets = await rt.db.list_media_assets(platform, work_id)
        downloads = await rt.db.list_downloads(work_id=work_id, limit=200)
        downloads = [d for d in downloads if d["platform"] == platform]
        for d in downloads:
            d.pop("headers", None)
        tree = await rt.db.comment_tree(platform, work_id, root_limit=12, root_offset=0, reply_limit=3)
        metadata_file = rt.collector.metadata_path_for_work(work)
        return {"work": _clean_work(work), "assets": assets, "downloads": downloads, "comments": tree,
                "metadata_file": str(metadata_file), "metadata_exists": metadata_file.exists()}

    @app.delete("/api/works/{platform}/{work_id}")
    async def delete_work(platform: str, work_id: str, request: Request):
        rt = rt_of(request)
        await rt.db.delete_work(platform, work_id)
        return {"ok": True}

    @app.get("/api/works/{platform}/{work_id}/comments")
    async def work_comments(platform: str, work_id: str, request: Request, root_limit: int = Query(20, ge=1, le=100),
                            root_offset: int = Query(0, ge=0), reply_limit: int = Query(5, ge=0, le=100),
                            root_id: str | None = None, limit: int = Query(200, ge=1, le=1000)):
        rt = rt_of(request)
        if root_id is not None:
            replies = await rt.db.list_comments(platform, work_id, level=2, root_id=root_id, limit=limit, offset=0)
            return {"root_id": root_id, "replies": replies, "total": len(replies)}
        tree = await rt.db.comment_tree(platform, work_id, root_limit=root_limit, root_offset=root_offset, reply_limit=reply_limit)
        return tree

    @app.post("/api/works/{platform}/{work_id}/collect-comments")
    async def recollect_comments(platform: str, work_id: str, body: CommentsBody, request: Request):
        rt = rt_of(request)
        work = await rt.db.get_work(platform, work_id)
        if not work:
            raise HTTPException(404, "作品不存在或尚未采集")
        task_id = await rt.new_task("collect_comments", f"补充评论 · {platform} · {work_id}", platform=platform,
                                    payload={"platform": platform, "work_id": work_id, "options": body.options}, priority=6)
        return {"task_id": task_id}

    @app.get("/api/works/{platform}/{work_id}/export")
    async def export_work(platform: str, work_id: str, request: Request, format: str = "json"):
        rt = rt_of(request)
        work = await rt.db.get_work(platform, work_id)
        if not work:
            raise HTTPException(404, "作品不存在或尚未采集")
        if format == "csv":
            path = await rt.collector.export_comments_csv(platform, work_id)
            return FileResponse(str(path), filename=path.name, media_type="text/csv")
        path = await rt.collector.export_work_metadata(platform, work_id)
        return FileResponse(str(path), filename=path.name, media_type="application/json")

    # ------------------------------------------------------------------ 下载
    @app.get("/api/downloads")
    async def downloads(request: Request, task_id: int | None = None, status: str | None = None, work_id: str | None = None,
                        limit: int = Query(80, ge=1, le=500)):
        rt = rt_of(request)
        rows = await rt.db.list_downloads(task_id=task_id, status=status, work_id=work_id, limit=limit)
        for d in rows:
            d.pop("headers", None)
        return {"items": rows, "summary": await rt.db.download_summary(task_id)}

    @app.post("/api/downloads/{job_id}/action")
    async def download_action(job_id: int, body: ActionBody, request: Request):
        rt = rt_of(request)
        job = await rt.db.get_download(job_id)
        if not job:
            raise HTTPException(404, "下载任务不存在")
        if body.action == "pause":
            await rt.downloader.pause_job(job_id)
        elif body.action in {"resume", "retry"}:
            await rt.downloader.resume_job(job_id)
        elif body.action == "cancel":
            await rt.downloader.cancel_job(job_id)
        else:
            raise StreamKeeperError("不支持的下载操作", code="BAD_ACTION")
        job = await rt.db.get_download(job_id)
        if job:
            job.pop("headers", None)
        return {"job": job}

    # ------------------------------------------------------------------ 直播
    @app.get("/api/live/discover")
    async def live_discover(request: Request, platform: str | None = None, limit: int = Query(6, ge=1, le=20), refresh: bool = False):
        rt = rt_of(request)
        cache = request.app.state.live_discover_cache
        key = f"{platform or 'all'}:{limit}"
        cached = cache.get(key)
        if cached and not refresh and time.time() - cached[0] < 30:
            return {**cached[1], "cached": True}
        out: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        targets = [platform] if platform else list(rt.registry.adapters.keys())

        async def fetch(p: str):
            adapter = rt.registry.get(p)
            if not hasattr(adapter, "list_live_rooms"):
                return p, []
            rooms = await adapter.list_live_rooms(limit=limit)
            return p, rooms

        results = await asyncio.gather(*[fetch(p) for p in targets], return_exceptions=True)
        for p, res in zip(targets, results):
            if isinstance(res, BaseException):
                errors.append({"platform": p, "message": str(res)[:200]})
                continue
            _, rooms = res
            for r in rooms:
                out.append({
                    "platform": p, "room_key": r.room_key, "room_id": r.room_id, "title": r.title,
                    "anchor_name": r.anchor_name, "anchor_avatar": r.anchor_avatar, "cover_url": r.cover_url,
                    "online_count": r.online_count, "is_live": r.is_live,
                    "streams": [{"quality": s.quality, "label": s.label, "media_type": s.media_type, "bitrate": s.bitrate} for s in r.streams],
                    "stream_count": len(r.streams), "danmaku_available": r.danmaku_available, "danmaku_note": r.danmaku_note,
                })
        payload = {"items": out, "errors": errors, "fetched_at": now_ts()}
        cache[key] = (time.time(), payload)
        return {**payload, "cached": False}

    @app.post("/api/live/start")
    async def live_start(body: LiveStartBody, request: Request):
        rt = rt_of(request)
        platform = body.platform or ""
        room_key = body.room_key or ""
        url = body.url or ""
        if url:
            target = await rt.registry.resolve(url)
            if target.kind != "live":
                raise StreamKeeperError("该链接不是直播间链接", code="BAD_INPUT")
            platform, room_key = target.platform, target.target_id
        if not platform or not room_key:
            raise StreamKeeperError("请提供直播间链接或 platform + room_key", code="BAD_INPUT")
        payload = {"platform": platform, "room_key": room_key, "url": url, "quality": body.quality or "best",
                   "record": body.record, "danmaku": body.danmaku, "danmaku_categories": body.danmaku_categories,
                   "options": {**body.options, **({"url": url} if url else {})}}
        task_id = await rt.new_task("live_record", f"直播录制 · {platform} · {room_key}", platform=platform, payload=payload, priority=8,
                                    max_attempts=1)
        return {"task_id": task_id, "platform": platform, "room_key": room_key, "task": await rt.db.get_task(task_id)}

    @app.get("/api/live/sessions")
    async def live_sessions(request: Request, active_only: bool = False, limit: int = Query(30, ge=1, le=100)):
        rt = rt_of(request)
        rows = await rt.db.list_live_sessions(active_only=active_only, limit=limit)
        out = []
        for s in rows:
            item = dict(s)
            item["options"] = {k: v for k, v in (s.get("options") or {}).items() if k != "danmaku_cursor"}
            segments = await rt.db.list_live_segments(int(s["id"]))
            item["segment_count"] = len(segments)
            item["segments_bytes"] = sum(int(x.get("size_bytes") or 0) for x in segments)
            item["categories"] = await rt.db.danmaku_category_counts(int(s["id"]))
            out.append(item)
        return {"items": out}

    @app.get("/api/live/sessions/{session_id}")
    async def live_session_detail(session_id: int, request: Request):
        rt = rt_of(request)
        s = await rt.db.get_live_session(session_id)
        if not s:
            raise HTTPException(404, "直播会话不存在")
        segments = await rt.db.list_live_segments(session_id)
        task = await rt.db.get_task(int(s["task_id"])) if s.get("task_id") else None
        s["options"] = {k: v for k, v in (s.get("options") or {}).items() if k != "danmaku_cursor"}
        return {"session": s, "segments": segments, "categories": await rt.db.danmaku_category_counts(session_id),
                "task": task, "total_bytes": sum(int(x.get("size_bytes") or 0) for x in segments)}

    @app.get("/api/live/sessions/{session_id}/danmaku")
    async def live_danmaku(session_id: int, request: Request, categories: str | None = None, after_id: int = 0,
                           search: str = "", limit: int = Query(80, ge=1, le=500)):
        rt = rt_of(request)
        s = await rt.db.get_live_session(session_id)
        if not s:
            raise HTTPException(404, "直播会话不存在")
        cats = [c.strip() for c in (categories or "").split(",") if c.strip()] or None
        rows = await rt.db.list_danmaku(session_id, categories=cats, after_id=after_id, search=search, limit=limit)
        return {"items": rows, "categories": await rt.db.danmaku_category_counts(session_id), "note": s.get("danmaku_note") or "",
                "last_id": max([int(r.get("id") or 0) for r in rows], default=after_id)}

    @app.post("/api/live/sessions/{session_id}/stop")
    async def live_stop(session_id: int, request: Request):
        rt = rt_of(request)
        s = await rt.db.get_live_session(session_id)
        if not s:
            raise HTTPException(404, "直播会话不存在")
        await rt.live.stop_session(session_id, reason="用户手动停止")
        return {"ok": True, "session": await rt.db.get_live_session(session_id)}

    # ------------------------------------------------------------------ 订阅
    @app.get("/api/subscriptions")
    async def subscriptions(request: Request):
        rt = rt_of(request)
        rows = await rt.db.list_subscriptions()
        out = []
        for s in rows:
            item = dict(s)
            works = await rt.db.list_subscription_works(int(s["id"]), limit=3)
            item["recent_works"] = works
            item["recent_events"] = await rt.db.list_monitor_events(int(s["id"]), limit=4)
            out.append(item)
        return {"items": out}

    @app.post("/api/subscriptions")
    async def create_subscription(body: SubscriptionBody, request: Request):
        rt = rt_of(request)
        sub = await rt.subscriptions.create_subscription(url=body.url, interval_sec=body.interval_sec, options=body.options)
        return {"subscription": sub}

    @app.patch("/api/subscriptions/{sub_id}")
    async def patch_subscription(sub_id: int, body: SubscriptionPatch, request: Request):
        rt = rt_of(request)
        sub = await rt.subscriptions.update_subscription(sub_id, enabled=body.enabled, interval_sec=body.interval_sec, options=body.options)
        if not sub:
            raise HTTPException(404, "订阅不存在")
        return {"subscription": sub}

    @app.delete("/api/subscriptions/{sub_id}")
    async def delete_subscription(sub_id: int, request: Request):
        rt = rt_of(request)
        if not await rt.subscriptions.delete_subscription(sub_id):
            raise HTTPException(404, "订阅不存在")
        return {"ok": True}

    @app.post("/api/subscriptions/{sub_id}/check")
    async def check_subscription(sub_id: int, request: Request):
        rt = rt_of(request)
        sub = await rt.db.get_subscription(sub_id)
        if not sub:
            raise HTTPException(404, "订阅不存在")
        task_id = await rt.new_task("subscription_run", f"手动检查订阅 · {sub.get('account_name') or sub['account_key']}",
                                    platform=sub["platform"], payload={"subscription_id": sub_id, "trigger": "manual"}, priority=7)
        return {"task_id": task_id}

    @app.get("/api/subscriptions/{sub_id}/works")
    async def subscription_works(sub_id: int, request: Request, limit: int = Query(50, ge=1, le=200)):
        rt = rt_of(request)
        sub = await rt.db.get_subscription(sub_id)
        if not sub:
            raise HTTPException(404, "订阅不存在")
        return {"items": await rt.db.list_subscription_works(sub_id, limit=limit)}

    @app.get("/api/subscriptions/{sub_id}/events")
    async def subscription_events(sub_id: int, request: Request, limit: int = Query(50, ge=1, le=200)):
        rt = rt_of(request)
        sub = await rt.db.get_subscription(sub_id)
        if not sub:
            raise HTTPException(404, "订阅不存在")
        return {"items": await rt.db.list_monitor_events(sub_id, limit=limit)}

    # ------------------------------------------------------------------ 规则
    @app.get("/api/rules")
    async def list_rules(request: Request):
        rt = rt_of(request)
        return {"items": await rt.rules.summary(), "limits": rt.limiter.snapshot(), "rule_sync_url": settings.rules_sync_url or ""}

    @app.get("/api/rules/{platform}")
    async def get_rule(platform: str, request: Request):
        rt = rt_of(request)
        try:
            return {"rule": rt.rules.get(platform)}
        except StreamKeeperError as exc:
            raise HTTPException(404, exc.message)

    @app.put("/api/rules/{platform}")
    async def put_rule(platform: str, request: Request, replace: bool = True):
        rt = rt_of(request)
        try:
            body = await request.json()
        except Exception:
            raise StreamKeeperError("规则必须是合法 JSON", code="BAD_RULE")
        if not isinstance(body, dict):
            raise StreamKeeperError("规则必须是 JSON 对象", code="BAD_RULE")
        result = await rt.rules.apply(platform, body, replace=replace, source="api")
        return {"result": result, "rule": rt.rules.get(platform)}

    @app.post("/api/rules/{platform}/reload")
    async def reload_rule(platform: str, request: Request):
        rt = rt_of(request)
        return {"result": await rt.rules.reload_builtin(platform), "rule": rt.rules.get(platform)}

    @app.post("/api/rules/sync")
    async def sync_rules(request: Request):
        rt = rt_of(request)
        body = {}
        try:
            body = await request.json()
        except Exception:
            pass
        url = (body or {}).get("url") or settings.rules_sync_url
        if not url:
            raise StreamKeeperError("请配置 STREAMKEEPER_RULES_SYNC_URL 或在请求中提供 url", code="BAD_INPUT")
        return {"result": await rt.rules.sync_remote(url)}

    # ------------------------------------------------------------------ 身份 / 设置 / 风控
    @app.get("/api/identities")
    async def identities(request: Request):
        rt = rt_of(request)
        return {"items": await rt.list_identities(), "cookie_mode": settings.cookie_mode,
                "guest_first": settings.cookie_mode in {"guest_first", "guest_only"},
                "limits": rt.limiter.snapshot(), "risk_events": await rt.db.list_risk_events(limit=10)}

    @app.post("/api/identities")
    async def save_identity(body: IdentityBody, request: Request):
        rt = rt_of(request)
        if body.kind == "guest":
            res = await rt.set_manual_guest_cookie(body.platform, body.cookie)
            return {"ok": True, "result": res, "identity": await rt.identity_summary(body.platform, "guest")}
        if body.kind == "login":
            ident = await rt.save_login_cookie(body.platform, body.cookie, body.label or "登录态 Cookie")
            return {"ok": True, "identity": ident}
        raise StreamKeeperError("kind 必须是 login 或 guest", code="BAD_INPUT")

    @app.delete("/api/identities/{platform}/{kind}")
    async def delete_identity(platform: str, kind: str, request: Request):
        rt = rt_of(request)
        await rt.db.execute("DELETE FROM platform_identities WHERE platform=? AND kind=?", (platform, kind))
        if platform == "douyin" and kind == "guest":
            await rt.db.set_setting("douyin_guest_cookie", "")
            adapter = rt.registry.adapters.get("douyin")
            if adapter:
                adapter.client._guest = None
        if platform == "kuaishou" and kind == "guest":
            adapter = rt.registry.adapters.get("kuaishou")
            if adapter:
                adapter.client._did = None
        if kind == "login":
            adapter = rt.registry.adapters.get(platform)
            if adapter and hasattr(adapter, "client") and hasattr(adapter.client, "clear_login_cache"):
                adapter.client.clear_login_cache()
        rt.bus.publish("identity.updated", platform=platform, kind=kind, deleted=True)
        return {"ok": True}

    @app.get("/api/risk")
    async def risk(request: Request):
        rt = rt_of(request)
        return {"events": await rt.db.list_risk_events(limit=60), "limits": rt.limiter.snapshot()}

    @app.get("/api/settings")
    async def get_app_settings(request: Request):
        rt = rt_of(request)
        return {
            "app_name": settings.app_name, "version": APP_VERSION, "cookie_mode": settings.cookie_mode,
            "default_quality": settings.default_quality, "max_workers": settings.max_workers,
            "platform_concurrency": settings.platform_concurrency, "download_concurrency": settings.download_concurrency,
            "segment_seconds": settings.segment_seconds, "auto_convert": settings.auto_convert,
            "scheduler_interval": settings.scheduler_interval, "rules_sync_url": settings.rules_sync_url or "",
            "ffmpeg_bin": settings.ffmpeg_bin, "ffmpeg_found": bool(shutil.which(settings.ffmpeg_bin)),
            "data_dir": str(settings.data_dir), "hf": await rt.storage.status(),
            "identities": await rt.list_identities(),
            "auth": rt.auth.status() if rt.auth else {}, "segment_max_mb": settings.segment_max_mb,
        }

    # ------------------------------------------------------------------ Hugging Face Bucket
    @app.get("/api/storage/status")
    async def storage_status(request: Request):
        rt = rt_of(request)
        return await rt.storage.status()

    @app.get("/api/storage/objects")
    async def storage_objects(request: Request, limit: int = Query(100, ge=1, le=500)):
        rt = rt_of(request)
        return {"items": await rt.storage.list_objects(limit)}

    @app.get("/api/storage/bucket")
    async def storage_bucket(request: Request):
        rt = rt_of(request)
        return {"info": await rt.storage.bucket_info(), "status": await rt.storage.status()}

    @app.get("/api/storage/remote")
    async def storage_remote(request: Request, prefix: str = ""):
        rt = rt_of(request)
        return {"items": await rt.storage.remote_tree(prefix), "prefix": prefix}

    @app.post("/api/storage/sync")
    async def storage_sync(body: StorageSyncBody, request: Request):
        rt = rt_of(request)
        if not rt.storage.writable():
            raise StreamKeeperError("同步需要配置 STREAMKEEPER_HF_BUCKET 与 STREAMKEEPER_HF_TOKEN", code="HF_NOT_CONFIGURED")
        payload: dict[str, Any] = {"only_missing": body.only_missing}
        if body.paths:
            payload["paths"] = body.paths
        task_id = await rt.new_task("storage_sync", "同步到 Hugging Face Bucket", payload=payload, priority=3)
        return {"task_id": task_id, "task": await rt.db.get_task(task_id)}

    @app.post("/api/storage/restore")
    async def storage_restore(body: StorageRestoreBody, request: Request):
        rt = rt_of(request)
        return {"restored": await rt.storage.download_file(body.remote_path)}

    # ------------------------------------------------------------------ 本地媒体与直播片段
    @app.get("/api/media/asset/{asset_id}")
    async def media_asset(asset_id: int, request: Request):
        rt = rt_of(request)
        row = await rt.db.fetchone("SELECT * FROM media_assets WHERE id=?", (asset_id,))
        if not row:
            raise HTTPException(404, "媒体资源不存在")
        path = Path(row["local_path"])
        if not path.exists():
            raise HTTPException(404, "本地文件不存在或已被移动")
        return FileResponse(str(path), filename=path.name, content_disposition_type="inline",
                            media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    @app.get("/api/live/segments/{segment_id}/file")
    async def live_segment_file(segment_id: int, request: Request, download: bool = False):
        rt = rt_of(request)
        row = await rt.db.fetchone("SELECT * FROM live_segments WHERE id=?", (segment_id,))
        if not row:
            raise HTTPException(404, "片段不存在")
        path = Path(row["path"])
        if not path.exists():
            raise HTTPException(404, "片段文件不存在")
        mt = mimetypes.guess_type(path.name)[0] or "video/mp2t"
        return FileResponse(str(path), filename=path.name,
                            content_disposition_type="attachment" if download else "inline", media_type=mt)

    @app.get("/api/live/segments/{segment_id}/preview")
    async def live_segment_preview(segment_id: int, request: Request):
        rt = rt_of(request)
        row = await rt.db.fetchone("SELECT * FROM live_segments WHERE id=?", (segment_id,))
        if not row:
            raise HTTPException(404, "片段不存在")
        src = Path(row["path"])
        if not src.exists():
            raise HTTPException(404, "片段文件不存在")
        if src.suffix.lower() == ".mp4":
            return FileResponse(str(src), filename=src.name, content_disposition_type="inline", media_type="video/mp4")
        preview = src.with_suffix(".preview.mp4")
        if not preview.exists() or preview.stat().st_mtime < src.stat().st_mtime:
            ffmpeg = shutil.which(settings.ffmpeg_bin) or settings.ffmpeg_bin
            tmp = preview.with_suffix(".tmp.mp4")
            proc = await asyncio.create_subprocess_exec(
                ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-c", "copy", "-movflags", "+faststart", str(tmp),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, err = await asyncio.wait_for(proc.communicate(), timeout=60)
            except asyncio.TimeoutError:
                proc.kill()
                raise StreamKeeperError("片段转封装超时", code="FFMPEG_TIMEOUT", http_status=504)
            if proc.returncode != 0 or not tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise StreamKeeperError(f"片段暂不支持浏览器预览（转封装失败：{err.decode(errors='ignore')[:120]}）", code="PREVIEW_FAILED", http_status=415)
            os.replace(tmp, preview)
        return FileResponse(str(preview), filename=preview.name, content_disposition_type="inline", media_type="video/mp4")

    @app.post("/api/identities/{platform}/refresh")
    async def refresh_identity(platform: str, request: Request):
        rt = rt_of(request)
        adapter = rt.registry.adapters.get(platform)
        if not adapter:
            raise StreamKeeperError(f"不支持的平台：{platform}", code="BAD_INPUT")
        if platform == "douyin":
            try:
                await adapter.client.refresh_guest()
            except Exception as exc:
                raise StreamKeeperError(f"刷新抖音游客身份失败：{exc}", code="GUEST_REFRESH_FAILED", http_status=502)
        elif platform == "kuaishou":
            adapter.client._did = None
            await adapter.client._guest_did()
        else:
            raise StreamKeeperError("该平台暂不支持刷新游客身份", code="BAD_INPUT")
        rt.bus.publish("identity.updated", platform=platform, kind="guest")
        return {"ok": True, "identity": await rt.identity_summary(platform, "guest")}

    # ------------------------------------------------------------------ 静态前端
    if STATIC_DIR.exists():
        assets = STATIC_DIR / "assets"
        if assets.exists():
            app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/")
        async def index():
            idx = STATIC_DIR / "index.html"
            if idx.exists():
                return FileResponse(str(idx), headers={"Cache-Control": "no-cache"})
            return JSONResponse({"app": settings.app_name, "message": "前端文件尚未构建"})

        @app.get("/favicon.ico")
        async def favicon():
            ico = STATIC_DIR / "favicon.svg"
            if ico.exists():
                return FileResponse(str(ico), media_type="image/svg+xml")
            raise HTTPException(404)

    return app


app = create_app()


def main() -> None:
    import logging.handlers
    from pathlib import Path

    import uvicorn

    cfg = get_settings()
    cfg.ensure_dirs()
    log_path = Path(cfg.log_file) if cfg.log_file else (cfg.data_dir / "logs" / "streamvault.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        handlers.append(logging.handlers.RotatingFileHandler(
            str(log_path), maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8",
        ))
    except Exception:
        pass
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers, force=True,
    )
    # 第三方 HTTP 客户端默认 INFO 会打印每次请求的完整签名 URL，长直播/大批量场景会迅速放大日志，统一降到 WARNING
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger(__name__).info("日志输出：%s", log_path)
    uvicorn.run("streamkeeper.api.app:app", host=cfg.host, port=cfg.port, reload=False, log_level=cfg.log_level.lower())