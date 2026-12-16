"""订阅监测服务。

支持四类监测目标（同一套调度/任务/事件体系）：
- user：账号新作品监测（首检建基线，新作品自动创建采集任务）；
- work：单条作品评论监测（检测新增一级评论/二级回复并入库、产生事件）；
- live：直播间开播/下播监测（开播自动创建多画质录制+弹幕任务，下播记录事件并收尾）；
- 弹幕监测由直播录制会话的弹幕协程实时完成，事件/分类写入 danmaku 表并可通过 SSE 实时查看。
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from streamkeeper.core.errors import NotFoundError, OfflineError, PlatformError, UnsupportedUrlError
from streamkeeper.core.models import ResolvedTarget
from streamkeeper.db.database import now_ts

logger = logging.getLogger(__name__)

KIND_LABELS = {"user": "账号作品", "work": "作品评论", "live": "直播间开播"}


class SubscriptionService:
    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.bus = runtime.bus

    # ------------------------------------------------------------------ 工具
    async def _log(self, task_id: int | None, message: str, level: str = "info") -> None:
        if task_id:
            try:
                await self.db.add_task_log(task_id, message, level=level)
            except Exception:
                pass

    def _load_cursor(self, sub: dict[str, Any]) -> dict[str, Any]:
        raw = sub.get("last_cursor") or ""
        if isinstance(raw, dict):
            return raw
        try:
            val = json.loads(raw) if raw else {}
            return val if isinstance(val, dict) else {}
        except Exception:
            return {}

    async def _set_state(self, sub_id: int, **fields: Any) -> None:
        allowed = {"last_checked_at", "last_work_at", "last_cursor", "last_status", "last_error", "new_count",
                   "account_name", "avatar"}
        sets: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "last_cursor" and not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False)[:20000]
            sets.append(f"{key}=?")
            params.append(value)
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(now_ts())
        params.append(sub_id)
        await self.db.execute(f"UPDATE subscriptions SET {', '.join(sets)} WHERE id=?", params)

    async def _fetch_posts(self, sub: dict[str, Any], *, preview: bool = False) -> tuple[dict[str, Any], list[Any]]:
        adapter = self.rt.registry.get(sub["platform"])
        if sub["platform"] == "douyin":
            key = sub.get("account_key") or sub.get("url") or ""
        else:
            key = sub.get("url") or sub.get("account_key") or ""
        page = await adapter.fetch_user_posts(key)
        return page.author or {}, page.items or []

    def _target_for_sub(self, sub: dict[str, Any], opts: dict[str, Any], kind: str) -> ResolvedTarget:
        stored = opts.get("target")
        if isinstance(stored, dict) and stored.get("platform") and stored.get("target_id"):
            try:
                return ResolvedTarget(platform=stored.get("platform") or sub["platform"], kind=stored.get("kind") or kind,
                                      target_id=str(stored.get("target_id") or ""), url=stored.get("url") or "",
                                      extra=dict(stored.get("extra") or {}))
            except Exception:
                pass
        return ResolvedTarget(platform=sub["platform"], kind=kind, target_id=str(sub.get("account_key") or ""),
                              url=sub.get("url") or "")

    # ------------------------------------------------------------------ 创建 / 更新 / 删除
    async def create_subscription(self, *, url: str, interval_sec: int = 900, options: dict[str, Any] | None = None) -> dict[str, Any]:
        target = await self.rt.registry.resolve(url)
        platform = target.platform
        adapter = self.rt.registry.get(platform)
        interval = max(60, min(int(interval_sec or 900), 86400))
        opts = {k: v for k, v in (options or {}).items() if v is not None}
        opts["target"] = target.as_dict()

        if target.kind == "user":
            kind = "user"
            if platform == "douyin":
                fetch_key = target.target_id
            else:
                # 快手主页必须保留完整 App 分享链接的 shareToken 等 query
                fetch_key = target.url or target.target_id
            page = await adapter.fetch_user_posts(fetch_key)
            author = page.author or {}
            if not author and not page.items:
                raise NotFoundError("无法读取该账号信息，请检查链接或稍后重试")
            account_key = target.target_id
            canonical_url = target.url or fetch_key
            if platform == "douyin" and not canonical_url.startswith("http"):
                canonical_url = f"https://www.douyin.com/user/{account_key}"
            defaults = {"download": True, "include_comments": True, "quality": "best", "auto_download": True}
            merged = {**defaults, **opts, "source": "subscription"}
            name = str(author.get("nickname") or author.get("user_name") or account_key)
            avatar = str(author.get("avatar") or "")
        elif target.kind == "work":
            kind = "work"
            work = await adapter.fetch_work(target)
            account_key = f"work:{work.work_id}"
            canonical_url = target.url or getattr(work, "share_url", "") or url
            defaults = {"include_replies": True, "max_replies": 30, "max_new_comments": 100, "max_pages": 2,
                        "collect_existing": False, "auto_download_comments": False}
            merged = {**defaults, **opts}
            opts = merged
            merged["work_id"] = str(work.work_id)
            desc = (getattr(work, "desc", "") or "").strip().replace("\n", " ")
            name = desc[:36] or f"作品 {work.work_id}"
            avatar = str(getattr(work, "author_avatar", "") or "")
        elif target.kind == "live":
            kind = "live"
            rec = None
            try:
                rec = await adapter.fetch_live_room(target.target_id if str(target.target_id).startswith("http") else (target.url or target.target_id), need_streams=False)
            except (OfflineError, PlatformError):
                rec = None
            room_key = target.target_id
            account_key = f"live:{room_key}"
            canonical_url = target.url or url
            defaults = {"auto_record": True, "quality": "best", "danmaku": True, "danmaku_categories": [],
                        "segment_seconds": 10, "segment_max_mb": 0, "record": True}
            merged = {**defaults, **opts}
            opts = merged
            merged["room_key"] = room_key
            name = (getattr(rec, "anchor_name", "") or getattr(rec, "title", "") or room_key) if rec else room_key
            avatar = str(getattr(rec, "anchor_avatar", "") or "") if rec else ""
        else:
            raise UnsupportedUrlError("暂时只支持账号主页、单条作品（评论监测）或直播间链接作为订阅目标")

        opts.setdefault("kind_label", KIND_LABELS.get(kind, kind))
        sub_id = await self.db.create_subscription(
            platform=platform, kind=kind, account_key=account_key,
            account_name=name, avatar=avatar, url=canonical_url, interval_sec=interval, options=opts,
        )
        sub = await self.db.get_subscription(sub_id)
        self.bus.publish("subscription.updated", subscription_id=sub_id, action="created", kind=kind)
        return sub  # type: ignore[return-value]

    async def update_subscription(self, sub_id: int, *, enabled: bool | None = None, interval_sec: int | None = None,
                                  options: dict[str, Any] | None = None) -> dict[str, Any] | None:
        sub = await self.db.get_subscription(sub_id)
        if not sub:
            return None
        sets, params = [], []
        if enabled is not None:
            sets.append("enabled=?"); params.append(1 if enabled else 0)
        if interval_sec is not None:
            sets.append("interval_sec=?"); params.append(max(60, min(int(interval_sec), 86400)))
        if options is not None:
            merged = dict(sub.get("options") or {}); merged.update(options)
            sets.append("options_json=?"); params.append(json.dumps(merged, ensure_ascii=False))
        if sets:
            sets.append("updated_at=?"); params.append(now_ts()); params.append(sub_id)
            await self.db.execute(f"UPDATE subscriptions SET {', '.join(sets)} WHERE id=?", params)
            self.bus.publish("subscription.updated", subscription_id=sub_id, action="updated", kind=sub.get("kind") or "user")
        return await self.db.get_subscription(sub_id)

    async def delete_subscription(self, sub_id: int) -> bool:
        sub = await self.db.get_subscription(sub_id)
        if not sub:
            return False
        await self.db.execute("DELETE FROM subscriptions WHERE id=?", (sub_id,))
        self.bus.publish("subscription.updated", subscription_id=sub_id, action="deleted", kind=sub.get("kind") or "user")
        return True

    # ------------------------------------------------------------------ 调度入口
    async def run_task(self, task: dict[str, Any]) -> dict[str, Any]:
        payload = task.get("payload") or {}
        sub_id = int(payload.get("subscription_id") or 0)
        return await self.check_subscription(sub_id, task_id=int(task["id"]), trigger=str(payload.get("trigger") or "schedule"))

    async def check_subscription(self, sub_id: int, *, task_id: int | None = None, trigger: str = "manual") -> dict[str, Any]:
        sub = await self.db.get_subscription(sub_id)
        if not sub:
            raise NotFoundError("订阅不存在")
        platform = sub["platform"]
        kind = sub.get("kind") or "user"
        opts = dict(sub.get("options") or {})
        await self._set_state(sub_id, last_status="checking")
        if task_id:
            await self.db.add_task_log(task_id, f"开始检查{ KIND_LABELS.get(kind, kind)}订阅：{sub['account_name'] or sub['account_key']}（{platform}）")
            await self.db.update_task(task_id, progress=15, heartbeat_at=now_ts())
        try:
            if kind == "work":
                result = await self._check_work(sub, opts, task_id, trigger)
            elif kind == "live":
                result = await self._check_live(sub, opts, task_id, trigger)
            else:
                result = await self._check_user(sub, opts, task_id, trigger)
            return result
        except Exception as exc:
            now = now_ts()
            await self._set_state(sub_id, last_status="error", last_error=str(exc)[:300], last_checked_at=now)
            self.bus.publish("subscription.checked", subscription_id=sub_id, platform=platform, kind=kind,
                             error=str(exc)[:200], new_count=0)
            raise

    # ------------------------------------------------------------------ 账号作品监测
    async def _check_user(self, sub: dict[str, Any], opts: dict[str, Any], task_id: int | None, trigger: str) -> dict[str, Any]:
        sub_id = int(sub["id"])
        platform = sub["platform"]
        author, items = await self._fetch_posts(sub)
        if author:
            await self.db.upsert_author(platform, author)
        work_ids = [str(w.work_id) for w in items if getattr(w, "work_id", "")]
        first_check = int(sub.get("last_checked_at") or 0) == 0
        new_ids = await self.db.record_subscription_works(sub_id, platform, work_ids)
        created_tasks: list[int] = []
        auto_download = bool(opts.get("auto_download", True))
        collect_existing = bool(opts.get("collect_existing", False))
        work_map = {str(w.work_id): w for w in items}
        if (not first_check or collect_existing) and auto_download:
            for wid in new_ids[:40]:
                item = work_map.get(wid)
                url = getattr(item, "share_url", "") if item else ""
                if not url:
                    url = f"https://www.douyin.com/video/{wid}" if platform == "douyin" else f"https://www.kuaishou.com/short-video/{wid}"
                collect_opts = {
                    "download": opts.get("download", True), "quality": opts.get("quality", "best"),
                    "include_comments": opts.get("include_comments", True),
                    "include_replies": opts.get("include_replies", True),
                    "max_comments": opts.get("max_comments", 200),
                    "max_replies": opts.get("max_replies", 50),
                    "comment_pages": opts.get("comment_pages", 20),
                    "download_cover": opts.get("download_cover", True),
                    "download_comment_media": opts.get("download_comment_media", True),
                    "source": "subscription",
                }
                child_id = await self.db.create_task(
                    "collect", f"订阅更新 · {author.get('nickname') or sub['account_name'] or sub['account_key']} · {wid}",
                    platform=platform, payload={"url": url, "options": collect_opts}, priority=6,
                    parent_id=task_id,
                )
                created_tasks.append(child_id)
                desc = (getattr(item, "desc", "") or "").strip().replace("\n", " ")[:90] if item else ""
                await self.db.add_monitor_event(
                    sub_id, platform, "user", f"work:{wid}", desc or f"新作品 {wid}",
                    {"work_id": wid, "url": url, "task_id": child_id, "work_type": getattr(item, "work_type", "") if item else ""},
                )
        now = now_ts()
        new_count = len(new_ids) if (not first_check or collect_existing) else 0
        await self._set_state(
            sub_id, last_checked_at=now,
            last_work_at=now if new_count > 0 else int(sub.get("last_work_at") or 0),
            last_status="idle", last_error="", new_count=new_count,
            account_name=str(author.get("nickname") or sub.get("account_name") or ""),
            avatar=str(author.get("avatar") or sub.get("avatar") or ""),
        )
        if task_id:
            await self.db.add_task_log(
                task_id,
                f"检查完成：发现 {len(work_ids)} 条作品，" + ("首次检查已建立基线（不自动下载历史作品）" if first_check and not collect_existing else f"新增 {new_count} 条，已创建 {len(created_tasks)} 个采集任务"),
            )
            await self.db.update_task(task_id, progress=95, heartbeat_at=now)
        result = {"subscription_id": sub_id, "platform": platform, "kind": "user", "checked": len(work_ids), "new_ids": new_ids,
                  "new_count": new_count, "first_check": first_check, "created_tasks": created_tasks, "trigger": trigger}
        self.bus.publish("subscription.checked", subscription_id=sub_id, platform=platform, kind="user", new_count=new_count,
                         first_check=first_check, created_tasks=created_tasks, account_name=sub.get("account_name") or "")
        return result

    # ------------------------------------------------------------------ 作品评论监测
    async def _check_work(self, sub: dict[str, Any], opts: dict[str, Any], task_id: int | None, trigger: str) -> dict[str, Any]:
        sub_id = int(sub["id"])
        platform = sub["platform"]
        adapter = self.rt.registry.get(platform)
        target = self._target_for_sub(sub, opts, "work")
        if not target.target_id and sub.get("url"):
            target = await self.rt.registry.resolve(sub["url"])
        work = await adapter.fetch_work(target)
        work_id = str(work.work_id or "")
        if not work_id:
            raise PlatformError("作品监测无法解析作品 ID")
        await self.db.upsert_work(work.as_dict(), source="subscription")
        cursor = self._load_cursor(sub)
        first_check = int(sub.get("last_checked_at") or 0) == 0
        collect_existing = bool(opts.get("collect_existing", False))
        seen_list = [str(x) for x in (cursor.get("seen") or []) if x]
        seen = set(seen_list)
        baseline = first_check and not collect_existing
        max_new = max(1, min(int(opts.get("max_new_comments") or 100), 500))
        max_pages = max(1, min(int(opts.get("max_pages") or 2), 10))
        include_replies = bool(opts.get("include_replies", True))
        max_replies = max(0, min(int(opts.get("max_replies") or 30), 200))

        new_roots: list[Any] = []
        page_cursor = ""
        pages = 0
        hit_seen = False
        while pages < max_pages and len(new_roots) < max_new:
            pages += 1
            if task_id:
                check = await self.db.get_task(task_id)
                if check and check["status"] in {"paused", "cancelled"}:
                    raise __import__("asyncio").CancelledError()
                await self.db.update_task(task_id, heartbeat_at=now_ts())
            page = await adapter.fetch_comment_page(work_id, page_cursor)
            roots = [c for c in (page.items or []) if getattr(c, "level", 1) == 1 and getattr(c, "comment_id", "")]
            if not roots:
                break
            for c in roots:
                if c.comment_id in seen:
                    hit_seen = True
                    break
                if baseline:
                    seen.add(c.comment_id)
                    seen_list.append(c.comment_id)
                    continue
                seen.add(c.comment_id)
                seen_list.append(c.comment_id)
                new_roots.append(c)
                if len(new_roots) >= max_new:
                    break
            if hit_seen or baseline or not page.has_more or not page.next_cursor or page.next_cursor == page_cursor:
                break
            page_cursor = page.next_cursor

        saved = 0
        replies_saved = 0
        if new_roots and not baseline:
            to_save: list[dict[str, Any]] = [c.as_dict() for c in new_roots]
            reply_rows: list[Any] = []
            if include_replies and max_replies > 0:
                for root in new_roots[: min(len(new_roots), 25)]:
                    try:
                        rp = await adapter.fetch_comment_page(work_id, "", root_comment_id=root.comment_id)
                    except Exception as exc:
                        await self._log(task_id, f"评论 {root.comment_id} 回复拉取失败：{exc}", level="warn")
                        continue
                    replies = [r for r in (rp.items or []) if getattr(r, "comment_id", "")]
                    for r in replies[:max_replies]:
                        r.level = 2
                        r.root_id = root.comment_id
                        if not r.parent_id:
                            r.parent_id = root.comment_id
                        reply_rows.append(r)
            if reply_rows:
                saved += await self.db.upsert_comments(platform, work_id, [r.as_dict() for r in reply_rows])
                replies_saved = len(reply_rows)
            saved += await self.db.upsert_comments(platform, work_id, to_save)
            for c in new_roots:
                title = f"{c.user_name or '观众'}：{(c.text or '[图片/表情]').replace(chr(10), ' ')[:100]}"
                await self.db.add_monitor_event(
                    sub_id, platform, "work", f"comment:{c.comment_id}", title,
                    {"work_id": work_id, "comment_id": c.comment_id, "user_name": c.user_name,
                     "root_id": c.comment_id, "like_count": c.like_count, "images": c.images[:4] if c.images else [],
                     "sticker_url": c.sticker_url, "create_time": c.create_time},
                )
        # 只保留最近 500 个已见评论 ID，避免 last_cursor 无限增长
        seen_list = list(dict.fromkeys(seen_list))[-500:]
        cursor.update({"seen": seen_list, "work_id": work_id, "last_pages": pages})
        now = now_ts()
        new_count = len(new_roots)
        desc = (getattr(work, "desc", "") or "").strip().replace("\n", " ")
        await self._set_state(
            sub_id, last_checked_at=now, last_work_at=now if new_count else int(sub.get("last_work_at") or 0),
            last_cursor=cursor, last_status="idle", last_error="", new_count=new_count,
            account_name=(sub.get("account_name") or desc[:36] or f"作品 {work_id}"),
            avatar=str(getattr(work, "author_avatar", "") or sub.get("avatar") or ""),
        )
        if task_id:
            if baseline:
                await self.db.add_task_log(task_id, f"首次检查完成：已建立评论基线（{len(seen_list)} 条一级评论）")
            else:
                await self.db.add_task_log(
                    task_id, f"评论检查完成：新增一级评论 {new_count} 条，二级回复 {replies_saved} 条，写入 {saved} 条"
                )
            await self.db.update_task(task_id, progress=95, heartbeat_at=now)
        result = {"subscription_id": sub_id, "platform": platform, "kind": "work", "work_id": work_id,
                  "new_count": new_count, "new_comment_ids": [c.comment_id for c in new_roots],
                  "saved": saved, "replies_saved": replies_saved, "first_check": first_check, "trigger": trigger}
        self.bus.publish("subscription.checked", subscription_id=sub_id, platform=platform, kind="work",
                         new_count=new_count, first_check=first_check, account_name=sub.get("account_name") or "")
        return result

    # ------------------------------------------------------------------ 直播间监测
    async def _active_live_task(self, platform: str, room_key: str, url: str) -> int | None:
        tasks = await self.db.list_tasks(status="active", type_="live_record", limit=100)
        for t in tasks:
            payload = t.get("payload") or {}
            if payload.get("platform") != platform:
                continue
            if payload.get("room_key") in {room_key, url} or (payload.get("options") or {}).get("url") == url:
                return int(t["id"])
        return None

    async def _check_live(self, sub: dict[str, Any], opts: dict[str, Any], task_id: int | None, trigger: str) -> dict[str, Any]:
        sub_id = int(sub["id"])
        platform = sub["platform"]
        adapter = self.rt.registry.get(platform)
        target = self._target_for_sub(sub, opts, "live")
        url = str(getattr(target, "url", "") or sub.get("url") or "")
        room_key = str(opts.get("room_key") or target.target_id or sub.get("account_key") or "")
        if url and (not room_key or room_key.startswith("live:")):
            room_key = url
        cursor = self._load_cursor(sub)
        was_live = cursor.get("live")
        was_room_id = str(cursor.get("room_id") or "")
        room = None
        fetch_error: Exception | None = None
        fetch_key = room_key
        if platform == "kuaishou" and url.startswith("http"):
            fetch_key = url
        try:
            room = await adapter.fetch_live_room(fetch_key, need_streams=False)
        except OfflineError as exc:
            fetch_error = exc
        except Exception as exc:  # 网络/风控错误：保持原状态，不误报下播
            fetch_error = exc
        now = now_ts()
        created_task: int | None = None
        new_count = 0
        events: list[str] = []
        auto_record = bool(opts.get("auto_record", True))
        if room is not None and room.is_live:
            rid = room.room_id or was_room_id or room_key
            active_id = await self._active_live_task(platform, room_key, url) if auto_record else None
            # 兜底：房间仍在播，但上次录制任务失败/被停止/进程重启丢失（was_live 仍为 True）时自动补建录制任务
            if auto_record and active_id is None:
                live_payload = {
                    "platform": platform, "room_key": room_key, "url": url,
                    "quality": opts.get("quality") or "best", "record": bool(opts.get("record", True)),
                    "danmaku": bool(opts.get("danmaku", True)),
                    "danmaku_categories": opts.get("danmaku_categories") or [],
                    "options": {"url": url,
                                "segment_seconds": opts.get("segment_seconds", 10),
                                "segment_max_mb": opts.get("segment_max_mb", 0)},
                }
                created_task = await self.db.create_task(
                    "live_record",
                    f"订阅开播录制 · {room.anchor_name or sub.get('account_name') or room_key} · {room.title[:24]}",
                    platform=platform, payload=live_payload, priority=8, parent_id=task_id, max_attempts=1,
                )
                if was_live is True:
                    await self._log(task_id, f"直播间仍在播且无进行中的录制任务，补建录制任务 #{created_task}")
                else:
                    await self._log(task_id, f"已创建直播录制任务 #{created_task}")
            if was_live is not True:
                new_count = 1
                event_key = f"live_started:{rid}:{now}"
                await self.db.add_monitor_event(
                    sub_id, platform, "live", event_key, f"开播：{room.title[:80] or room.anchor_name or room_key}",
                    {"room_key": room_key, "room_id": rid, "title": room.title, "anchor_name": room.anchor_name,
                     "task_id": created_task or active_id, "online_count": room.online_count},
                )
                events.append("live_started")
                await self._log(task_id, f"检测到开播：{room.anchor_name or ''} {room.title[:40]}" +
                                (f"，已创建录制任务 #{created_task}" if created_task else (f"，复用进行中的录制任务 #{active_id}" if active_id else "，自动录制未开启")))
            cursor.update({"live": True, "room_id": rid, "title": room.title, "anchor_name": room.anchor_name,
                           "last_live_at": now, "task_id": created_task or active_id or cursor.get("task_id")})
            await self._set_state(
                sub_id, last_checked_at=now, last_work_at=cursor.get("last_work_at") or sub.get("last_work_at") or int(sub.get("last_work_at") or 0),
                last_cursor=cursor, last_status="live", last_error="", new_count=new_count,
                account_name=room.anchor_name or sub.get("account_name") or room_key,
                avatar=room.anchor_avatar or sub.get("avatar") or "",
            )
            if room.title and room.title != sub.get("account_name") and room.anchor_name:
                pass
        elif fetch_error is not None and not isinstance(fetch_error, OfflineError):
            await self._set_state(sub_id, last_checked_at=now, last_status="error", last_error=str(fetch_error)[:300])
            raise fetch_error
        else:
            if was_live is True:
                event_key = f"live_stopped:{was_room_id or room_key}:{cursor.get('last_live_at') or now}"
                await self.db.add_monitor_event(
                    sub_id, platform, "live", event_key, f"已下播：{cursor.get('anchor_name') or sub.get('account_name') or ''}",
                    {"room_key": room_key, "room_id": was_room_id, "last_live_at": cursor.get("last_live_at"),
                     "title": cursor.get("title") or ""},
                )
                events.append("live_stopped")
                await self._log(task_id, "检测到直播已结束，已记录下播事件")
            cursor.update({"live": False, "room_id": was_room_id or room_key, "last_checked_offline_at": now})
            await self._set_state(sub_id, last_checked_at=now, last_cursor=cursor, last_status="idle",
                                  last_error="", new_count=0)
        if task_id:
            await self.db.add_task_log(task_id, "直播监测完成：" + ("直播中" if room and room.is_live else "未开播/已下播"))
            await self.db.update_task(task_id, progress=95, heartbeat_at=now)
        result = {"subscription_id": sub_id, "platform": platform, "kind": "live", "live": bool(room and room.is_live),
                  "room_id": getattr(room, "room_id", was_room_id), "title": getattr(room, "title", ""),
                  "new_count": new_count, "created_task": created_task, "events": events, "trigger": trigger}
        self.bus.publish("subscription.checked", subscription_id=sub_id, platform=platform, kind="live",
                         new_count=new_count, live=result["live"], events=events, account_name=sub.get("account_name") or "")
        return result