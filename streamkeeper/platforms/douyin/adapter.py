from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from streamkeeper.core.errors import NotFoundError, OfflineError, PlatformError, UnsupportedUrlError
from streamkeeper.core.models import CommentRecord, LiveRoomRecord, ResolvedTarget, WorkRecord, host_allowed
from streamkeeper.platforms.base import CommentPage, DanmakuPollResult, DanmakuPoller, PlatformAdapter, UserPostsPage
from streamkeeper.platforms.douyin.api import DouyinClient, LIVE, WWW
from streamkeeper.platforms.douyin.parser import (
    extract_aweme, normalize_aweme, normalize_comment, normalize_room,
)
from streamkeeper.platforms.douyin.proto import decode_live_response

logger = logging.getLogger(__name__)


class DouyinDanmakuPoller(DanmakuPoller):
    """基于已实测可用的 signed im/fetch 游标接口，无需 WebSocket 握手。

    每次轮询返回新消息、服务端 cursor / internal_ext 和心跳间隔；游标保存在 live_sessions.options，
    网络抖动或进程重启后可以从中断位置继续拉取。
    """

    def __init__(self, adapter: "DouyinAdapter", session: dict[str, Any]):
        self.adapter = adapter
        self.session = session
        self.client: DouyinClient = adapter.client
        self.room_id = str(session.get("room_id") or "")
        self.room_key = str(session.get("room_key") or "")

    async def poll(self, cursor: dict[str, Any]) -> DanmakuPollResult:
        if not self.room_id:
            raise PlatformError("缺少抖音直播间 room_id，无法建立弹幕游标")
        guest = await self.client.ensure_guest()
        webid = str(guest["device"].get("webid") or "")
        fields: list[tuple[str, Any]] = [
            ("resp_content_type", "protobuf"), ("did_rule", "3"), ("device_id", ""),
            ("app_name", "douyin_web"), ("endpoint", "live_pc"), ("support_wrds", "1"),
            ("user_unique_id", webid), ("identity", "audience"), ("need_persist_msg_count", "15"),
            ("insert_task_id", ""), ("live_reason", ""), ("room_id", self.room_id),
            ("version_code", "180800"), ("last_rtt", "0"), ("live_id", "1"), ("aid", "6383"),
            ("fetch_rule", "1"), ("cursor", str(cursor.get("cursor") or "")),
            ("internal_ext", str(cursor.get("internal_ext") or "")), ("device_platform", "web"),
            ("cookie_enabled", "true"), ("screen_width", "1920"), ("screen_height", "1080"),
            ("browser_language", "zh-CN"), ("browser_platform", "Win32"),
            ("browser_name", "Mozilla"), ("browser_version", self.client.ua.replace("Mozilla/", "")),
            ("browser_online", "true"), ("tz_name", "Asia/Shanghai"),
        ]
        payload = await self.client.signed_get(
            "https://live.douyin.com/webcast/im/fetch/",
            fields,
            host="live.douyin.com",
            referer=f"{LIVE}/{self.room_key}",
            live=True,
            response_bytes=True,
            timeout=20.0,
            retries=1,
        )
        decoded = decode_live_response(payload, room_id=self.room_id)
        events = [{**e, "platform": "douyin", "room_id": self.room_id} for e in decoded["events"]]
        new_cursor = {
            "cursor": decoded["cursor"] or cursor.get("cursor") or "",
            "internal_ext": decoded["internal_ext"] or cursor.get("internal_ext") or "",
            "polled_at": decoded["now"] or 0,
        }
        return DanmakuPollResult(events=events, cursor=new_cursor, heartbeat=decoded["heartbeat"], note="")


class DouyinAdapter(PlatformAdapter):
    name = "douyin"
    label = "抖音"

    def __init__(self, *, settings: Any, db: Any, limiter: Any, gate: Any, bus: Any, rules: dict[str, Any]):
        super().__init__(settings=settings, db=db, limiter=limiter, gate=gate, bus=bus, rules=rules)
        self.client = DouyinClient(settings=settings, db=db, limiter=limiter, gate=gate, bus=bus, rules=rules)

    async def close(self) -> None:
        await self.client.close()

    def update_rules(self, rules: dict[str, Any]) -> None:
        self.rules = rules
        self.client.update_rules(rules)

    @property
    def _hosts(self) -> list[str]:
        return self.rules.get("hosts") or ["douyin.com", "iesdouyin.com"]

    def match_url(self, url: str) -> ResolvedTarget | None:
        text = (url or "").strip()
        if not text:
            return None
        # 支持直接输入纯数字作品 ID 或直播间号（采集工作台/订阅内部调用）
        if re.fullmatch(r"\d{8,}", text):
            return ResolvedTarget(platform="douyin", kind="live" if len(text) <= 12 else "work", target_id=text, url=f"{LIVE}/{text}" if len(text) <= 12 else f"{WWW}/video/{text}")
        if not text.startswith("http"):
            m = re.search(r"https?://[^\s]+", text)
            if not m:
                return None
            text = m.group(0)
        try:
            parsed = urlparse(text)
            host = (parsed.hostname or "").lower()
            path = unquote(parsed.path or "")
        except Exception:
            return None
        if not host_allowed(text, self._hosts):
            return None
        # 直播
        if host in {"live.douyin.com", "webcast.douyin.com", "webcast.amemv.com"}:
            seg = [s for s in path.split("/") if s]
            # App 分享链：v.douyin.com → webcast.amemv.com/douyin/webcast/reflow/<room_id>
            if "reflow" in seg:
                idx = seg.index("reflow")
                if idx + 1 < len(seg) and seg[idx + 1].isdigit():
                    return ResolvedTarget(platform="douyin", kind="live", target_id=seg[idx + 1], url=text,
                                          extra={"reflow_url": text, "live_room_id": seg[idx + 1]})
            if host == "webcast.amemv.com":
                return None
            if len(seg) >= 3 and seg[0] == "webcast" and seg[1] == "reflow" and seg[2].isdigit():
                return ResolvedTarget(platform="douyin", kind="live", target_id=seg[2], url=text)
            if seg and seg[0].isdigit():
                return ResolvedTarget(platform="douyin", kind="live", target_id=seg[0], url=text)
            return None
        m = re.search(r"/(?:share/)?(?:video|note)/(\d{8,})", path)
        if m:
            return ResolvedTarget(platform="douyin", kind="work", target_id=m.group(1), url=text)
        qs = parse_qs(parsed.query)
        modal = (qs.get("modal_id") or [""])[0]
        if modal.isdigit() and len(modal) >= 8:
            return ResolvedTarget(platform="douyin", kind="work", target_id=modal, url=text)
        m = re.search(r"/(?:share/)?user/([A-Za-z0-9_-]{16,})", path)
        if m:
            return ResolvedTarget(platform="douyin", kind="user", target_id=m.group(1), url=text)
        return None

    async def expand_url(self, url: str) -> str:
        return await self.client.expand_short_url(url)

    async def fetch_work(self, target: ResolvedTarget) -> WorkRecord:
        aweme_id = str(target.target_id or "").strip()
        if not re.fullmatch(r"\d{8,}", aweme_id):
            raise UnsupportedUrlError("抖音作品 ID 格式不正确")
        path = urlparse(self.rules["endpoints"]["work_detail"]).path
        data = await self.client.signed_get(
            path,
            [("aweme_id", aweme_id), ("request_source", "600"), ("origin_type", "video_page")],
            referer=f"{WWW}/video/{aweme_id}",
        )
        aweme = extract_aweme(data)
        if not aweme:
            # 图文在部分入口返回 aweme_detail 为空但 status_code=0，可回退至分享页 OG 解析
            aweme = await self._fetch_work_fallback(aweme_id)
        if not aweme:
            raise NotFoundError("抖音作品不存在、已删除或仅登录可见", detail={"work_id": aweme_id})
        return normalize_aweme(aweme)

    async def _fetch_work_fallback(self, aweme_id: str) -> dict[str, Any] | None:
        """兜底：iesdouyin 分享页内嵌 _ROUTER_DATA（游客可访问），不依赖签名。"""
        try:
            client = await self.client._client()
            res = await client.get(
                f"https://www.iesdouyin.com/share/video/{aweme_id}/",
                headers={"user-agent": self.client.ua, "referer": f"{WWW}/"},
                timeout=12.0,
            )
            if res.status_code != 200:
                return None
            text = res.text
            m = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", text, re.S)
            if not m:
                return None
            import json
            data = json.loads(m.group(1))
            loader = data.get("loaderData") or {}
            for v in loader.values():
                if isinstance(v, dict):
                    info = v.get("videoInfoRes") or {}
                    items = info.get("item_list") or []
                    if items:
                        return items[0]
        except Exception as exc:
            logger.debug("抖音分享页兜底解析失败 %s: %s", aweme_id, exc)
        return None

    async def fetch_comment_page(self, work_id: str, cursor: str = "", *, root_comment_id: str = "") -> CommentPage:
        limits = self.rules.get("limits") or {}
        if root_comment_id:
            path = urlparse(self.rules["endpoints"]["comment_replies"]).path
            fields = [
                ("item_id", work_id), ("comment_id", root_comment_id), ("cut_version", "1"),
                ("cursor", str(cursor or 0)), ("count", str(limits.get("reply_page_size") or 20)), ("item_type", "0"),
            ]
            data = await self.client.signed_get(path, fields, referer=f"{WWW}/video/{work_id}")
            raw_items = data.get("comments") or []
            items = [normalize_comment(c, root_comment_id=root_comment_id, work_id=work_id) for c in raw_items if isinstance(c, dict)]
            return CommentPage(
                items=items, next_cursor=str(data.get("cursor") or ""),
                has_more=bool(data.get("has_more")), total=int(data.get("total") or data.get("reply_comment_total") or 0), raw=data,
            )
        path = urlparse(self.rules["endpoints"]["comment_list"]).path
        fields = [
            ("aweme_id", work_id), ("cursor", str(cursor or 0)), ("count", str(limits.get("comment_page_size") or 20)),
            ("item_type", "0"), ("whale_cut_token", ""), ("cut_version", "1"), ("rcFT", ""),
        ]
        data = await self.client.signed_get(path, fields, referer=f"{WWW}/video/{work_id}")
        raw_items = data.get("comments") or []
        items = [normalize_comment(c, work_id=work_id) for c in raw_items if isinstance(c, dict)]
        for item in items:
            # 一级评论的回复总数由接口字段给出
            if not item.reply_count and isinstance(item.raw.get("reply_comment_total"), (int, str)):
                item.reply_count = int(item.raw["reply_comment_total"] or 0)
        return CommentPage(
            items=items, next_cursor=str(data.get("cursor") or ""), has_more=bool(data.get("has_more")),
            total=int(data.get("total") or 0), raw=data,
        )

    async def fetch_user_posts(self, account_key: str, cursor: str = "") -> UserPostsPage:
        sec_uid = str(account_key or "").strip()
        path = urlparse(self.rules["endpoints"]["user_posts"]).path
        first = not cursor or cursor == "0"
        limits = self.rules.get("limits") or {}
        fields = [
            ("sec_user_id", sec_uid), ("max_cursor", str(cursor or 0)), ("locate_query", "false"),
            ("show_live_replay_strategy", "1"), ("need_time_list", "1" if first else "0"), ("time_list_query", "0"),
            ("whale_cut_token", ""), ("cut_version", "1"), ("count", str(limits.get("posts_page_size") or 18)),
            ("publish_video_strategy_type", "2"), ("from_user_page", "1"),
        ]
        data = await self.client.signed_get(path, fields, referer=f"{WWW}/user/{sec_uid}")
        items = [normalize_aweme(a) for a in (data.get("aweme_list") or []) if isinstance(a, dict)]
        author: dict[str, Any] = {}
        if items:
            raw_a = items[0].raw.get("author") or {}
            author = {
                "author_id": items[0].author_id, "sec_uid": items[0].author_sec_uid,
                "unique_id": items[0].author_unique_id, "nickname": items[0].author_name,
                "avatar": items[0].author_avatar, "signature": str(raw_a.get("signature") or ""),
                "follower_count": int(raw_a.get("follower_count") or 0),
            }
            await self.db.upsert_author("douyin", author)
        return UserPostsPage(
            author=author, items=items, next_cursor=str(data.get("max_cursor") or ""),
            has_more=bool(data.get("has_more")), raw={"has_more": data.get("has_more"), "max_cursor": data.get("max_cursor")},
        )

    async def fetch_live_room(self, room_key: str, *, need_streams: bool = True) -> LiveRoomRecord:
        raw = str(room_key or "").strip()
        rid = ""
        if raw.startswith("http"):
            try:
                p = urlparse(raw)
                seg = [q for q in (unquote(p.path or "")).split("/") if q]
                if "reflow" in seg:
                    i = seg.index("reflow")
                    rid = seg[i + 1] if i + 1 < len(seg) else ""
                elif p.hostname in {"live.douyin.com", "webcast.douyin.com"}:
                    rid = next((q for q in seg if q.isdigit()), "")
            except Exception:
                rid = ""
            if rid and len(rid) > 15:
                # reflow room_id → web_rid（直播间对外号）：解析移动直播页内的 webRid
                rid = await self.client.resolve_live_web_rid(raw, rid) or rid
        else:
            rid = re.sub(r"\D", "", raw)
            if len(rid) > 15:
                rid = await self.client.resolve_live_web_rid("", rid) or rid
        if not (5 <= len(rid) <= 15):
            raise UnsupportedUrlError("抖音直播间号格式不正确（无法解析该直播分享链接）")
        path = urlparse(self.rules["endpoints"]["live_enter"]).path
        fields = [
            ("aid", "6383"), ("app_name", "douyin_web"), ("live_id", "1"), ("device_platform", "web"),
            ("language", "zh-CN"), ("enter_from", "page_refresh"), ("cookie_enabled", "true"),
            ("screen_width", "1920"), ("screen_height", "1080"), ("browser_language", "zh-CN"),
            ("browser_platform", "Win32"), ("browser_name", "Chrome"), ("browser_version", "155.0.0.0"),
            ("os_name", "Windows"), ("os_version", "10"), ("web_rid", rid), ("room_id_str", ""),
            ("enter_source", ""), ("is_need_double_stream", "false"), ("insert_task_id", ""), ("live_reason", ""),
        ]
        try:
            data = await self.client.signed_get(
                f"{LIVE}{path}", fields, host="live.douyin.com", referer=f"{LIVE}/{rid}", live=True
            )
        except NotFoundError:
            raise OfflineError("直播间不存在或已下播", detail={"room_key": rid})
        payload = (data or {}).get("data") or {}
        rooms = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rooms, list) or not rooms:
            raise OfflineError("直播间不存在或已下播", detail={"room_key": rid})
        qualities = self.rules.get("qualities") or {}
        rec = normalize_room(
            rooms[0], rid, payload.get("web_stream_url") or {},
            live_order=qualities.get("live_order"), live_labels=qualities.get("live_labels"),
        )
        if not need_streams:
            rec.streams = []
        return rec

    def make_danmaku_poller(self, session: dict[str, Any]) -> DanmakuPoller | None:
        return DouyinDanmakuPoller(self, session)

    def capability(self, key: str) -> bool:
        return bool((self.rules.get("capabilities") or {}).get(key))
    async def list_live_rooms(self, limit: int = 8) -> list[LiveRoomRecord]:
        """直播首页推荐流（live.douyin.com/webcast/feed/），返回当前在播房间与多档流。"""
        fields: list[tuple[str, Any]] = [
            ("aid", "6383"), ("app_name", "douyin_web"), ("live_id", "1"), ("device_platform", "web"),
            ("language", "zh-CN"), ("enter_from", "link_share"), ("cookie_enabled", "true"),
            ("screen_width", "1920"), ("screen_height", "1080"), ("browser_language", "zh-CN"),
            ("browser_platform", "Win32"), ("browser_name", "Chrome"), ("browser_version", "155.0.0.0"),
            ("os_name", "Windows"), ("os_version", "10"), ("channel", "channel_pc_web"),
            ("request_tag_from", "web"), ("need_map", "1"), ("liveid", "1"), ("is_draw", "1"),
            ("inner_from_drawer", "0"), ("custom_count", str(max(limit, 12))), ("action", "load_more"),
            ("action_type", "loadmore"), ("enter_source", "web_homepage_hot_web_live_card"),
            ("source_key", "web_homepage_hot_web_live_card"), ("maxtime", "0"),
        ]
        data = await self.client.signed_get(
            f"{LIVE}/webcast/feed/", fields, host="live.douyin.com", referer=f"{LIVE}/", live=True,
        )
        items = (data or {}).get("data") or []
        qualities = self.rules.get("qualities") or {}
        rooms: list[LiveRoomRecord] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            room = item.get("data") if isinstance(item.get("data"), dict) else item.get("room")
            if not isinstance(room, dict):
                continue
            owner = room.get("owner") or {}
            web_rid = str(item.get("web_rid") or owner.get("web_rid") or "")
            if not web_rid:
                continue
            try:
                rec = normalize_room(
                    room, web_rid, item.get("web_stream_url") or {},
                    live_order=qualities.get("live_order"), live_labels=qualities.get("live_labels"),
                )
            except Exception:
                continue
            if rec.streams and (rec.is_live or int(item.get("live_status") or 2) in {2, 3}):
                rec.is_live = True
                rec.status = "live"
                rec.raw = {"web_rid": web_rid}
                rooms.append(rec)
            if len(rooms) >= limit:
                break
        return rooms
