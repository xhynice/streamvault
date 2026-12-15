"""快手游客态客户端：SSR 页面与 H5 评论接口。

实测结论（2026-12-16）：
- c.kuaishou.com/fw/photo/{id} 游客直接可读，state 在 `window.INIT_STATE`（顶层 key 做了字符 +1 混淆，值仍是标准 JSON）；
- 评论仅 POST JSON 可用（GET 返回 result=1 但无数据）；游客需要 `did=web_<hex>` Cookie；
- 桌面直播页 live.kuaishou.com/u/{eid} 使用 `window.__INITIAL_STATE__`（含 undefined 字面量），playList[0] 中给多码率 FLV 与 HLS；
- 游客态直播弹幕 websocketinfo 返回 result=2 / 滑块，本客户端不强绕，由实现在能力位中显式降级。
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
import secrets
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from streamkeeper.core.errors import (
    NeedCaptchaError, NotFoundError, OfflineError, PlatformError, RiskControlError, StreamKeeperError, UnsupportedUrlError,
)
from streamkeeper.core.cache import AsyncTTLCache
from streamkeeper.core.models import host_allowed

logger = logging.getLogger(__name__)

C_BASE = "https://c.kuaishou.com"
LIVE_BASE = "https://live.kuaishou.com"

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36")
ACCEPT_LANG = "zh-CN,zh;q=0.9,en;q=0.8"


def _parse_cookie_header(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in re.split(r";\s*|\n+", (raw or "").strip()):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        if k and k not in {"Path", "Domain", "Expires", "Max-Age", "SameSite", "Secure", "HttpOnly"}:
            out[k] = v.strip()
    return out


class KuaishouClient:
    def __init__(self, *, settings: Any, db: Any, limiter: Any, gate: Any, bus: Any, rules: dict[str, Any]) -> None:
        self.settings = settings
        self.db = db
        self.limiter = limiter
        self.gate = gate
        self.bus = bus
        self.rules = rules
        self._http: httpx.AsyncClient | None = None
        self._did: str | None = None
        self._lock = asyncio.Lock()
        self._cache = AsyncTTLCache(maxsize=512)

    def update_rules(self, rules: dict[str, Any]) -> None:
        self.rules = rules

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            kwargs: dict[str, Any] = {
                "timeout": httpx.Timeout(float(self.settings.request_timeout), connect=10.0),
                "follow_redirects": False,
                "limits": httpx.Limits(max_connections=16, max_keepalive_connections=8),
            }
            if getattr(self.settings, "proxy", None):
                kwargs["proxy"] = self.settings.proxy
            self._http = httpx.AsyncClient(**kwargs)
        return self._http

    async def close(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    async def _guest_did(self) -> str:
        if self._did:
            return self._did
        async with self._lock:
            if self._did:
                return self._did
            row = await self.db.get_identity("kuaishou", "guest")
            if row and (row.get("cookies") or {}).get("did"):
                self._did = row["cookies"]["did"]
                return self._did
            did = "web_" + secrets.token_hex(16)
            cookies = {"did": did, "didv": did}
            device = {"ua_mobile": MOBILE_UA, "ua_desktop": DESKTOP_UA, "created_at": int(time.time())}
            await self.db.save_identity("kuaishou", "guest", cookies, device, label="快手游客 did", status="active")
            self._did = did
            return did

    async def cookie_header(self, *, include_login: bool = False) -> str:
        did = await self._guest_did()
        header = f"did={did}"
        if include_login:
            row = await self.db.get_identity("kuaishou", "login")
            if row and row.get("status") == "active":
                cookies = row.get("cookies") or {}
                header += "".join(f"; {k}={v}" for k, v in cookies.items() if v)
        return header

    def _map_result(self, result: int, msg: str) -> StreamKeeperError:
        codes = self.rules.get("error_codes") or {}
        if result in set(codes.get("risk_control") or []) or result == 2001:
            return NeedCaptchaError(f"快手触发风控验证：{msg or result}", detail={"upstream_result": result})
        if result in set(codes.get("rate_limited") or []):
            return RiskControlError(f"快手限流：{msg or result}", detail={"upstream_result": result})
        if result in set(codes.get("not_found") or []):
            return NotFoundError(f"快手内容不存在：{msg or result}", detail={"upstream_result": result})
        if result in set(codes.get("offline") or []):
            return OfflineError(f"快手直播间未开播：{msg or result}", detail={"upstream_result": result})
        return PlatformError(f"快手接口返回异常：{msg or result}", detail={"upstream_result": result})

    async def _get_page(self, url: str, *, desktop: bool = False, referer: str | None = None, allow_rewrite: bool = True) -> str:
        allowed = self.rules.get("hosts") or []
        if not host_allowed(url, allowed):
            raise UnsupportedUrlError("仅支持快手域名链接")
        current = url
        ua = DESKTOP_UA if desktop else MOBILE_UA
        for hop in range(5):
            await self.limiter.acquire("kuaishou")
            async with self.gate.semaphore("kuaishou"):
                headers = {
                    "user-agent": ua,
                    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
                               if desktop else "*/*"),
                    "accept-language": ACCEPT_LANG,
                    "cookie": await self.cookie_header(),
                    "referer": referer or ("https://live.kuaishou.com/" if desktop else f"{C_BASE}/"),
                }
                client = await self._client()
                try:
                    res = await client.get(current, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    self.limiter.failure("kuaishou", str(exc), risk=False)
                    raise PlatformError(f"快手页面请求网络异常：{exc.__class__.__name__}", retryable=True) from exc
                finally:
                    pass
            self.limiter.success("kuaishou")
            if 300 <= res.status_code < 400 and res.headers.get("location"):
                nxt = urljoin(current, res.headers["location"])
                if not host_allowed(nxt, allowed):
                    raise PlatformError("快手重定向到非白名单域名")
                current = nxt
                continue
            if res.status_code == 404:
                raise NotFoundError("快手内容不存在、已删除或暂不公开", detail={"url": current})
            if res.status_code == 429:
                cd = self.limiter.failure("kuaishou", "HTTP 429", risk=True)
                await self.db.add_risk_event("kuaishou", "http_429", "快手页面 HTTP 429", {"url": current, "cooldown": cd})
                raise RiskControlError(f"快手页面限流（429），冷却 {cd:.0f}s", detail={"cooldown_s": cd})
            if res.status_code >= 500:
                raise PlatformError(f"快手页面 HTTP {res.status_code}", retryable=True)
            if res.status_code >= 400:
                raise PlatformError(f"快手页面 HTTP {res.status_code}", detail={"http_status": res.status_code})
            text = res.text
            if "captcha" in current or "验证" in text[:2000] and len(text) < 8000:
                raise NeedCaptchaError("快手要求滑块验证，请在浏览器中人工验证后再试")
            if len(text) < 1000:
                raise PlatformError("快手返回了空壳页面，可能触发风控或链接无效", retryable=True)
            return text
        raise PlatformError("快手链接重定向次数过多", detail={"url": url})

    async def fetch_photo_page(self, photo_id: str, *, fresh: bool = False) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{5,64}", photo_id or ""):
            raise UnsupportedUrlError("快手作品 ID 格式不正确")
        key = f"ks:photo:{photo_id}"
        if fresh:
            self._cache.invalidate(key)
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("work") or 600)
        return await self._cache.get_or_load(key, ttl, lambda: self._get_page(f"{C_BASE}/fw/photo/{photo_id}"))

    async def fetch_user_page(self, raw: str) -> str:
        text = (raw or "").strip()
        if text.startswith("http"):
            url = text
        else:
            url = f"{C_BASE}/fw/user/{text}"
        key = f"ks:user:{url}"
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("user") or 300)
        return await self._cache.get_or_load(key, ttl, lambda: self._get_page(url))

    async def fetch_live_room_page(self, key: str) -> str:
        text = (key or "").strip()
        if text.startswith("http"):
            url = text
        else:
            url = f"{LIVE_BASE}/u/{text}"
        # 直播间状态变化快，仅做 8~15s 微缓存；录制会话每次刷新仍能及时感知下播
        key_ = f"ks:live:{url}"
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("live") or 12)
        return await self._cache.get_or_load(key_, ttl, lambda: self._get_page(url, desktop=True, referer=f"{LIVE_BASE}/"))

    async def fetch_live_home(self) -> str:
        return await self._get_page(f"{LIVE_BASE}/", desktop=True, referer=f"{LIVE_BASE}/")

    async def fetch_comments(self, photo_id: str, pcursor: str = "", root_comment_id: str = "") -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{5,64}", photo_id or ""):
            raise UnsupportedUrlError("快手作品 ID 格式不正确")
        body: dict[str, Any] = {"photoId": photo_id, "pcursor": str(pcursor or "")[:64]}
        if root_comment_id:
            body["rootCommentId"] = root_comment_id
        endpoint = (self.rules.get("endpoints") or {}).get("comment_list") or f"{C_BASE}/rest/wd/photo/comment/list"
        url = f"{endpoint}?kpn=KUAISHOU&kpf=PC_WEB"
        headers = {
            "user-agent": MOBILE_UA,
            "accept": "*/*",
            "accept-language": ACCEPT_LANG,
            "content-type": "application/json",
            "origin": C_BASE,
            "referer": f"{C_BASE}/fw/photo/{photo_id}",
            "cookie": await self.cookie_header(),
        }
        await self.limiter.acquire("kuaishou")
        async with self.gate.semaphore("kuaishou"):
            client = await self._client()
            try:
                res = await client.post(url, json=body, headers=headers, timeout=15.0)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                self.limiter.failure("kuaishou", str(exc), risk=False)
                raise PlatformError(f"快手评论请求网络异常：{exc.__class__.__name__}", retryable=True) from exc
        if res.status_code == 429:
            cd = self.limiter.failure("kuaishou", "HTTP 429", risk=True)
            await self.db.add_risk_event("kuaishou", "http_429", "快手评论 HTTP 429", {"cooldown": cd})
            raise RiskControlError(f"快手评论限流（429），冷却 {cd:.0f}s", detail={"cooldown_s": cd})
        if res.status_code >= 500:
            raise PlatformError(f"快手评论接口 HTTP {res.status_code}", retryable=True)
        if res.status_code >= 400:
            raise PlatformError(f"快手评论接口 HTTP {res.status_code}", detail={"http_status": res.status_code})
        try:
            data = res.json()
        except Exception as exc:
            raise PlatformError("快手评论接口返回非 JSON", retryable=True) from exc
        result = int(data.get("result") or 0)
        if result != 1:
            err = self._map_result(result, str(data.get("error_msg") or data.get("errorMsg") or ""))
            if isinstance(err, (NeedCaptchaError, RiskControlError)):
                cd = self.limiter.failure("kuaishou", f"result {result}", risk=True)
                await self.db.add_risk_event("kuaishou", "risk_result", err.message, {"result": result, "cooldown": cd})
                err.detail["cooldown_s"] = cd
            raise err
        self.limiter.success("kuaishou")
        return data

    async def fetch_live_danmaku_access(self, room_key: str, *, url: str = "") -> dict[str, Any]:
        """游客态换取快手弹幕 WebSocket 凭证。

        流程：移动端分享页（保留 shareToken 等 query）→ byUser 接口 → token / liveStreamId / wss 地址。
        接口返回 result=2 表示 IP 级频控，抛出带冷却时间的 RiskControlError 由弹幕循环退避重试。
        """
        key = str(room_key or "").strip()
        share_url = url.strip() if str(url or "").strip().startswith("http") else ""
        if not share_url:
            share_url = (self.rules.get("endpoints") or {}).get("live_room", f"{LIVE_BASE}/u/{{eid}}").format(eid=key)
        allowed = self.rules.get("hosts") or []
        if not host_allowed(share_url, allowed):
            raise UnsupportedUrlError("仅支持快手域名链接")
        client = await self._client()
        headers = {
            "user-agent": MOBILE_UA, "accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "accept-language": ACCEPT_LANG, "cookie": await self.cookie_header(),
        }
        await self.limiter.acquire("kuaishou")
        async with self.gate.semaphore("kuaishou"):
            try:
                page = await client.get(share_url, headers=headers, follow_redirects=True, timeout=15.0)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                self.limiter.failure("kuaishou", str(exc), risk=False)
                raise PlatformError(f"快手直播分享页网络异常：{exc.__class__.__name__}", retryable=True) from exc
        final_url = str(page.url)
        if not host_allowed(final_url, allowed):
            # livev.m.chenzhongtech.com 等子域已包含在 chenzhongtech.com 白名单中
            raise PlatformError("快手直播分享页重定向到非白名单域名")
        p = urlparse(final_url)
        from urllib.parse import parse_qs
        q = parse_qs(p.query)
        eid = key
        path_m = re.search(r"/(?:fw/)?(?:live|u)/([A-Za-z0-9_.-]{2,64})", p.path or "")
        if path_m:
            eid = path_m.group(1)
        if "eid" in q and q["eid"]:
            eid = q["eid"][0]
        # 对齐移动端 H5 分享页真实请求（不依赖登录 Cookie）：最终跳转域名（livev/v.m.chenzhongtech.com）
        # + 最小必要 body；额外字段或旧 kpn 容易触发 result=2 频控。
        eid_path = eid or key
        body: dict[str, Any] = {
            "source": 6, "eid": eid_path, "shareMethod": "card",
            "clientType": "WEB_OUTSIDE_SHARE_H5",
            "efid": (q.get("efid") or ["0"])[0],
            "timestamp": str(int(time.time() * 1000)),
            "shareObjectId": (q.get("shareObjectId") or [""])[0],
        }
        if q.get("shareId"):
            body["shareId"] = q["shareId"][0]
        kpn = (q.get("kpn") or ["GAME_ZONE"])[0] or "GAME_ZONE"
        endpoint = (self.rules.get("endpoints") or {}).get("live_by_user") or "https://livev.m.chenzhongtech.com/rest/k/live/byUser?kpn=KUAISHOU&kpf=OUTSIDE_IOS_H5&captchaToken="
        ep = urlparse(endpoint)
        endpoint = f"{p.scheme}://{p.netloc}{ep.path}?kpn={kpn}&kpf=OUTSIDE_IOS_H5&captchaToken="
        post_headers = {
            "user-agent": MOBILE_UA, "accept": "*/*", "accept-language": ACCEPT_LANG,
            "content-type": "application/json", "origin": f"{p.scheme}://{p.netloc}",
            "referer": final_url, "cookie": await self.cookie_header(),
        }
        await self.limiter.acquire("kuaishou")
        async with self.gate.semaphore("kuaishou"):
            try:
                res = await client.post(endpoint, json=body, headers=post_headers, timeout=15.0)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                self.limiter.failure("kuaishou", str(exc), risk=False)
                raise PlatformError(f"快手弹幕凭证请求网络异常：{exc.__class__.__name__}", retryable=True) from exc
        if res.status_code == 429:
            cd = self.limiter.failure("kuaishou", "HTTP 429", risk=True)
            await self.db.add_risk_event("kuaishou", "danmaku_429", "快手弹幕凭证接口 HTTP 429", {"cooldown": cd})
            raise RiskControlError(f"快手弹幕凭证接口限流，冷却 {cd:.0f}s", detail={"cooldown_s": cd})
        if res.status_code >= 500:
            raise PlatformError(f"快手弹幕凭证接口 HTTP {res.status_code}", retryable=True)
        if res.status_code >= 400:
            raise PlatformError(f"快手弹幕凭证接口 HTTP {res.status_code}", detail={"http_status": res.status_code})
        try:
            data = res.json()
        except Exception as exc:
            # 部分风控响应为 200 空 body 或 HTML
            cd = self.limiter.failure("kuaishou", "byUser non-json", risk=True)
            await self.db.add_risk_event("kuaishou", "danmaku_empty", "快手弹幕凭证接口返回非 JSON（可能风控/限流）",
                                         {"status": res.status_code, "body": res.text[:120], "cooldown": cd})
            raise RiskControlError("快手游客弹幕入口返回空响应或风控页，稍后自动重试", detail={"cooldown_s": cd}) from exc
        result = int(data.get("result") or 0)
        if result == 2:
            cd = self.limiter.failure("kuaishou", "byUser result=2", risk=True)
            await self.db.add_risk_event("kuaishou", "danmaku_rate_limited", "快手游客弹幕入口频控（result=2）",
                                         {"cooldown": cd, "eid": eid})
            raise RiskControlError(f"快手游客弹幕入口频控（操作太快了），冷却 {cd:.0f}s 后重试", detail={"cooldown_s": cd})
        if result != 1:
            self.limiter.failure("kuaishou", f"byUser result={result}", risk=False)
            raise PlatformError(f"快手弹幕凭证接口返回异常：result={result} {data.get('error_msg') or ''}", retryable=True)
        live_stream = data.get("liveStream") if isinstance(data.get("liveStream"), dict) else {}
        lsid = str(live_stream.get("liveStreamId") or data.get("liveStreamId") or "")
        token = str(data.get("token") or "")
        urls = data.get("webSocketAddresses") or []
        if not isinstance(urls, list):
            urls = []
        if live_stream.get("living") is False or data.get("living") is False:
            raise OfflineError("快手直播已停止，无法建立弹幕连接", detail={"eid": eid})
        if not token or not lsid or not urls:
            raise PlatformError("快手弹幕凭证不完整（缺少 token / liveStreamId / websocket 地址）", retryable=True)
        self.limiter.success("kuaishou")
        return {
            "token": token, "live_stream_id": lsid, "web_socket_addresses": [str(u) for u in urls if str(u).startswith("wss://")],
            "eid": eid, "room_title": str(live_stream.get("caption") or ""),
            "anchor_name": str(((live_stream.get("user") or {}) if isinstance(live_stream.get("user"), dict) else {}).get("user_name") or ""),
            "watching_count": int(data.get("watchingUserCount") or data.get("displayWatchingUserCount") or 0),
        }

    async def expand_short_url(self, url: str) -> str:
        allowed = self.rules.get("hosts") or []
        if not host_allowed(url, allowed):
            raise UnsupportedUrlError("仅支持快手域名链接")
        key = f"ks:short:{url}"
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("short_url") or 1800)
        return await self._cache.get_or_load(key, ttl, lambda: self._expand_short_uncached(url, allowed))

    async def _expand_short_uncached(self, url: str, allowed: list[str]) -> str:
        current = url
        client = await self._client()
        ua = MOBILE_UA
        for _ in range(5):
            # 快手部分短链宿主在本机网络下 522，但 302 Location 仍可用；先尝试原地址再回退 c.kuaishou.com
            candidates = [current]
            try:
                p = urlparse(current)
                host = (p.hostname or "").lower()
                if host in {"www.kuaishou.com", "m.gifshow.com", "www.gifshow.com", "m.chenzhongtech.com"}:
                    candidates.append(f"https://c.kuaishou.com{p.path}" + (f"?{p.query}" if p.query else ""))
            except Exception:
                pass
            nxt = None
            for cand in candidates:
                await self.limiter.acquire("kuaishou")
                async with self.gate.semaphore("kuaishou"):
                    try:
                        res = await client.get(cand, headers={"user-agent": ua, "accept": "*/*", "cookie": await self.cookie_header()}, timeout=10.0)
                    except Exception:
                        continue
                loc = res.headers.get("location")
                if 300 <= res.status_code < 400 and loc:
                    nxt = urljoin(cand, loc)
                    break
            if not nxt:
                break
            if not host_allowed(nxt, allowed):
                return current
            current = nxt
            if re.search(r"/(?:fw/)?(?:photo|short-video|user|live)/[A-Za-z0-9_.-]+", urlparse(current).path):
                # 对于直播页，完整 query（shareToken）必须保留
                return current
        return current
