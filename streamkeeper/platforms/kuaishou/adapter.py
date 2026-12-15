"""快手平台适配器：作品、评论（一二级）、主页作品（需有效分享链接）与直播多画质。"""
from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import unquote, urlparse

from streamkeeper.core.errors import (
    NeedCaptchaError, NotFoundError, OfflineError, PlatformError, UnsupportedUrlError,
)
from streamkeeper.core.models import LiveRoomRecord, ResolvedTarget, WorkRecord, clean_url, host_allowed, to_int
from streamkeeper.platforms.base import CommentPage, DanmakuPoller, PlatformAdapter, UserPostsPage
from streamkeeper.platforms.kuaishou.api import KuaishouClient
from streamkeeper.platforms.kuaishou.danmaku import KuaishouDanmakuPoller
from streamkeeper.platforms.kuaishou.parser import (
    find_deep, find_photo, normalize_comment, normalize_feed_item, normalize_live_item, normalize_photo,
    normalize_user_state, parse_state_from_html,
)

logger = logging.getLogger(__name__)


class KuaishouAdapter(PlatformAdapter):
    name = "kuaishou"
    label = "快手"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.client = KuaishouClient(
            settings=self.settings, db=self.db, limiter=self.limiter, gate=self.gate, bus=self.bus, rules=self.rules,
        )

    def update_rules(self, rules: dict[str, Any]) -> None:
        self.rules = rules
        self.client.update_rules(rules)

    async def close(self) -> None:
        await self.client.close()

    def capability(self, key: str) -> bool:
        return bool((self.rules.get("capabilities") or {}).get(key))

    # ------------------------------------------------------------------ URL 解析
    def match_url(self, url: str) -> ResolvedTarget | None:
        text = clean_url(url or "")
        if not text:
            return None
        m = re.search(r"https?://[^\s<>\"']+", text)
        candidate = m.group(0) if m else text
        allowed = self.rules.get("hosts") or []
        if not candidate.startswith("http"):
            if re.fullmatch(r"[A-Za-z0-9_-]{12,64}", candidate):
                return ResolvedTarget(platform="kuaishou", kind="work", target_id=candidate, url="")
            return None
        if not host_allowed(candidate, allowed):
            return None
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        try:
            path = unquote(parsed.path or "")
        except Exception:
            path = parsed.path or ""
        # 直播：/fw/live/{id}、/live/{id}、live.kuaishou.com/u/{eid}
        live_m = re.search(r"/(?:fw/)?live/([A-Za-z0-9_.-]{2,64})", path)
        if live_m and not path.startswith("/live_api"):
            return ResolvedTarget(platform="kuaishou", kind="live", target_id=live_m.group(1), url=candidate,
                                  extra={"source_url": candidate})
        if host.startswith("live.") or host.startswith("livev."):
            u_m = re.search(r"/(?:u|profile)/([A-Za-z0-9_.-]{2,64})", path)
            if u_m:
                return ResolvedTarget(platform="kuaishou", kind="live", target_id=u_m.group(1), url=candidate,
                                      extra={"source_url": candidate})
            return None
        photo_m = re.search(r"/(?:fw/)?(?:photo|short-video)/([A-Za-z0-9_-]{5,64})", path)
        if photo_m:
            return ResolvedTarget(platform="kuaishou", kind="work", target_id=photo_m.group(1), url=candidate)
        # 用户主页必须保留完整签名 query（shareToken/shareId/timestamp）
        user_m = re.search(r"/(?:fw/)?(?:user|profile)/([A-Za-z0-9_.-]{3,64})", path)
        if user_m:
            return ResolvedTarget(platform="kuaishou", kind="user", target_id=user_m.group(1), url=candidate,
                                  extra={"source_url": candidate, "has_share_query": bool(parsed.query)})
        return None

    async def expand_url(self, url: str) -> str:
        return await self.client.expand_short_url(clean_url(url))

    async def resolve(self, url: str) -> ResolvedTarget:
        text = clean_url(url or "")
        direct = self.match_url(text)
        if direct:
            return direct
        expanded = await self.expand_url(text)
        target = self.match_url(expanded)
        if target:
            target.extra.setdefault("expanded_url", expanded)
            return target
        if re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", text) and not text.startswith("http"):
            if len(text) >= 12:
                return ResolvedTarget(platform="kuaishou", kind="work", target_id=text, url="")
            return ResolvedTarget(platform="kuaishou", kind="user", target_id=text, url="",
                                  extra={"has_share_query": False})
        raise UnsupportedUrlError(f"无法识别的快手链接：{text[:80]}")

    # ------------------------------------------------------------------ 作品
    async def fetch_work(self, target: ResolvedTarget) -> WorkRecord:
        work_id = str(target.target_id or "").strip()
        html = await self.client.fetch_photo_page(work_id)
        state = parse_state_from_html(html)
        if not state:
            if "captcha" in html.lower():
                raise NeedCaptchaError("快手作品页要求验证码验证")
            raise PlatformError("快手作品页未包含 INIT_STATE 数据，可能触发风控或页面改版", retryable=True)
        photo = find_photo(state)
        if not photo:
            raise NotFoundError("快手作品不存在、已删除或暂不公开")
        return normalize_photo(photo)

    # ------------------------------------------------------------------ 评论
    async def fetch_comment_page(self, work_id: str, cursor: str = "", *, root_comment_id: str = "") -> CommentPage:
        data = await self.client.fetch_comments(work_id, cursor, root_comment_id)
        if root_comment_id:
            subs_map = data.get("subCommentsMap") or {}
            bucket = subs_map.get(str(root_comment_id)) or subs_map.get(root_comment_id) or {}
            if not isinstance(bucket, dict):
                bucket = {}
            raw_items = bucket.get("subComments") or []
            items = [normalize_comment(n, work_id, level=2, root_id=str(root_comment_id)) for n in raw_items if isinstance(n, dict)]
            total = len(items)
            for root in data.get("rootComments") or []:
                if isinstance(root, dict) and str(root.get("comment_id")) == str(root_comment_id):
                    total = to_int(root.get("subCommentCount")) or total
                    break
            next_cursor = str(bucket.get("pcursor") or data.get("pcursor") or "")
            has_more = bool(next_cursor and next_cursor != "no_more")
            return CommentPage(items=items, next_cursor="" if not has_more else next_cursor, has_more=has_more, total=total,
                               raw={"root_comment_id": root_comment_id, "pcursor": next_cursor})
        roots = data.get("rootComments") or []
        items = [normalize_comment(n, work_id, level=1) for n in roots if isinstance(n, dict)]
        next_cursor = str(data.get("pcursor") or "")
        has_more = bool(next_cursor and next_cursor != "no_more")
        return CommentPage(items=items, next_cursor="" if not has_more else next_cursor, has_more=has_more,
                           total=to_int(data.get("commentCount")) or len(items),
                           raw={"pcursor": next_cursor, "subCommentsCount": len(data.get("subCommentsMap") or {})})

    # ------------------------------------------------------------------ 用户作品
    async def fetch_user_posts(self, account_key: str, cursor: str = "") -> UserPostsPage:
        text = (account_key or "").strip()
        html = await self.client.fetch_user_page(text)
        state = parse_state_from_html(html)
        if not state:
            raise PlatformError("快手用户主页未包含状态数据，可能触发风控验证", retryable=True)
        user, posts = normalize_user_state(state, text)
        if not user and not posts:
            raise PlatformError(
                "快手游客态主页接口已启用风控验证（captchaToken/__NS_hxfalcon），直接访问 /fw/user/{eid} 只返回空壳页。"
                "请粘贴快手 App 分享的完整主页链接（包含 shareToken/shareId/timestamp 参数），或改用该账号的单条作品链接。",
                code="NEED_SHARE_LINK", detail={"user_key": text},
            )
        items = [normalize_feed_item(p) for p in posts]
        for item in items:
            if user:
                item.author_id = item.author_id or user.get("author_id", "")
                item.author_name = user.get("nickname", "")
                item.author_avatar = user.get("avatar", "")
                item.author_unique_id = user.get("eid", "") or user.get("unique_id", "")
        author = {**user, "author_id": user.get("author_id", "") or user.get("eid", ""), "sec_uid": ""}
        if author:
            await self.db.upsert_author("kuaishou", {
                "author_id": author.get("author_id") or author.get("eid"), "eid": author.get("eid"),
                "nickname": author.get("nickname"), "avatar": author.get("avatar"), "signature": author.get("signature", ""),
                "follower_count": author.get("follower_count", 0), "aweme_count": author.get("aweme_count", 0),
            })
        return UserPostsPage(author=author, items=items, next_cursor="", has_more=False,
                             raw={"note": "快手游客态仅返回首屏作品；自动订阅依赖有效的 App 分享链接"})

    # ------------------------------------------------------------------ 直播
    @staticmethod
    def _clean_room_key(room_key: str) -> str:
        text = (room_key or "").strip()
        if text.startswith("http"):
            parsed = urlparse(text)
            try:
                path = unquote(parsed.path or "")
            except Exception:
                path = parsed.path or ""
            m = re.search(r"/(?:fw/)?(?:live|u)/([A-Za-z0-9_.-]{2,64})", path)
            if m:
                return m.group(1)
        return text

    async def fetch_live_room(self, room_key: str, *, need_streams: bool = True) -> LiveRoomRecord:
        text = (room_key or "").strip()
        key = self._clean_room_key(text)
        html = await self.client.fetch_live_room_page(text)
        state = parse_state_from_html(html, live_desktop=True)
        if not state:
            if "captcha" in html.lower():
                raise NeedCaptchaError("快手直播页要求验证码验证")
            raise PlatformError("快手直播页未包含状态数据，可能页面改版", retryable=True)
        lr = state.get("liveroom") if isinstance(state.get("liveroom"), dict) else {}
        play_list = lr.get("playList") if isinstance(lr.get("playList"), list) else []
        rec: LiveRoomRecord | None = None
        if play_list and isinstance(play_list[0], dict):
            first = play_list[0]
            ls = first.get("liveStream") if isinstance(first.get("liveStream"), dict) else None
            if ls is not None:
                if "playUrls" in ls and not isinstance(ls.get("playUrls"), (dict, list)):
                    ls = dict(ls)
                rec = normalize_live_item(first, key, self.rules)
            elif first.get("url") or first.get("hlsPlayUrl"):
                rec = normalize_live_item({"liveStream": first, "isLiving": first.get("living", True)}, key, self.rules)
        if rec is None:
            # 兼容 H5 livev 页面：直接找 liveStream
            hit = find_deep(state, lambda n: isinstance(n.get("liveStream"), dict) and ("playUrls" in n["liveStream"] or "hlsPlayUrl" in n["liveStream"]))
            if hit:
                from streamkeeper.platforms.kuaishou.parser import normalize_live_mobile_item
                parent = find_deep(state, lambda n: isinstance(n, dict) and n.get("liveStream") is hit["liveStream"])
                rec = normalize_live_mobile_item(parent or hit, key, self.rules)
        if rec is None:
            raise OfflineError("快手直播间不存在或未开播", detail={"room_key": key})
        rec.room_key = key
        if not need_streams:
            rec.streams = []
        return rec

    def make_danmaku_poller(self, session: dict[str, Any]) -> DanmakuPoller | None:
        if not self.capability("danmaku"):
            return None
        return KuaishouDanmakuPoller(self, session)

    async def list_live_rooms(self, limit: int = 8) -> list[LiveRoomRecord]:
        """快手直播首页推荐（桌面 SSR），返回当前在播房间与多档流。"""
        html = await self.client.fetch_live_home()
        state = parse_state_from_html(html, live_desktop=True)
        if not state:
            return []
        home = state.get("home") if isinstance(state.get("home"), dict) else {}
        raw_items = home.get("homeLiveStream") if isinstance(home.get("homeLiveStream"), list) else []
        rooms: list[LiveRoomRecord] = []
        for item in raw_items[: max(1, limit)]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            author = item.get("author") or {}
            key = str(author.get("id") or item.get("id") or "")
            rec = normalize_live_item(item, key, self.rules, from_home=True)
            if rec.is_live:
                rooms.append(rec)
        return rooms