"""抖音游客态 HTTP 客户端：会话、签名编排、限流与错误归一，不解析业务字段。

关键取舍（2026-12-16 现网实测）：
- 游客身份 = 动态 ttwid + 页面生成的 UIFID_TEMP + 服务端绑定 webid；不内置任何人的登录 Cookie；
- UIFID_TEMP 由一次无头浏览器引导获取并缓存数天，后续请求全部是纯 Python 签名；
- Web API 使用 a_bogus + x-secsdk-web-signature；直播接口使用 live 宿主签名；
- 遇到 403 Argus / 空响应自动重建游客身份并仅重试一次，风控码进入自适应冷却。
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx

from streamkeeper.core.errors import (
    NeedCaptchaError, NeedLoginError, NotFoundError, PlatformError, RiskControlError, StreamKeeperError,
)
from streamkeeper.core.cache import AsyncTTLCache
from streamkeeper.core.models import host_allowed
from streamkeeper.platforms.douyin.guest_bootstrap import GuestBootstrapError, bootstrap_guest_cookies
from streamkeeper.platforms.douyin.signer import (
    ABogus, PROFILE_UA, fake_webid, random_ms_token, signed_url, sv_web_id,
)

logger = logging.getLogger(__name__)

WWW = "https://www.douyin.com"
LIVE = "https://live.douyin.com"
SEC_CH_UA = '"Google Chrome";v="155", "Chromium";v="155", "Not(A:Brand";v="24"'
ACCEPT_LANG = "zh-CN,zh;q=0.9,en;q=0.8,zh-TW;q=0.7,ja;q=0.6"
GUEST_TTL = 4 * 86400

# 直播 h5 端免登录 ticket-guard 客户端参数（来自现网页面探针，非账号凭据）
LIVE_GUARD_PUBLIC_KEY = "BA72rvmKaULHTGptkLfSVAtq5heCM6vyl4cFXZ/SRocRDOyIbR6BYYuMG/hUVSMjTQTUGv65MXf264/+XjXPviY="
LIVE_GUARD_COOKIES = {
    "bd_ticket_guard_client_data": "eyJiZC10aWNrZXQtZ3VhcmQtdmVyc2lvbiI6MiwiYmQtdGlja2V0LWd1YXJkLWl0ZXJhdGlvbi12ZXJzaW9uIjoxLCJiZC10aWNrZXQtZ3VhcmQtcmVlLXB1YmxpYy1rZXkiOiJCQTcycnZtS2FVTEhUR3B0a0xmU1ZBdHE1aGVDTTZ2eWw0Y0ZYWi9TUm9jUkRPeUliUjZCWVl1TUcvaFVWU01qVFFUVUd2NjVNWGYyNjQvK1hqWFB2aVk9IiwiYmQtdGlja2V0LWd1YXJkLXdlYi12ZXJzaW9uIjoyfQ%3D%3D",
    "bd_ticket_guard_client_web_domain": "2",
}


def encode_strict(value: Any) -> str:
    return quote(str(value if value is not None else ""), safe="-_.~")


def _web_params() -> list[tuple[str, str]]:
    return [
        ("device_platform", "webapp"), ("aid", "6383"), ("channel", "channel_pc_web"),
        ("update_version_code", "170400"), ("pc_client_type", "1"), ("pc_libra_divert", "Windows"),
        ("support_h265", "1"), ("support_dash", "1"), ("cpu_core_num", "20"),
        ("version_code", "170400"), ("version_name", "17.4.0"), ("cookie_enabled", "true"),
        ("screen_width", "2560"), ("screen_height", "1440"), ("browser_language", "zh-CN"),
        ("browser_platform", "Win32"), ("browser_name", "Chrome"), ("browser_version", "155.0.0.0"),
        ("browser_online", "true"), ("engine_name", "Blink"), ("engine_version", "155.0.0.0"),
        ("os_name", "Windows"), ("os_version", "10"), ("device_memory", "32"),
        ("platform", "PC"), ("downlink", "10"), ("effective_type", "4g"), ("round_trip_time", "0"),
    ]


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, min(180.0, float(value)))
    except ValueError:
        return None


class DouyinClient:
    def __init__(self, *, settings: Any, db: Any, limiter: Any, gate: Any, bus: Any, rules: dict[str, Any]) -> None:
        self.settings = settings
        self.db = db
        self.limiter = limiter
        self.gate = gate
        self.bus = bus
        self.rules = rules
        self.ua = PROFILE_UA
        self._http: httpx.AsyncClient | None = None
        self._identity_lock = asyncio.Lock()
        self._verify_lock = asyncio.Lock()
        self._abogus = ABogus(ua=self.ua)
        self._guest: dict[str, Any] | None = None
        self._login_cookie_header: str | None = None
        self._cache = AsyncTTLCache(maxsize=256)

    def update_rules(self, rules: dict[str, Any]) -> None:
        self.rules = rules

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            kwargs: dict[str, Any] = {
                "timeout": httpx.Timeout(float(self.settings.request_timeout), connect=10.0),
                "follow_redirects": False,
                "headers": {"user-agent": self.ua},
            }
            if getattr(self.settings, "proxy", None):
                kwargs["proxy"] = self.settings.proxy
            self._http = httpx.AsyncClient(**kwargs)
        return self._http

    async def close(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    # ------------------------------------------------------------------ 游客身份
    @staticmethod
    def _identity_valid(row: dict[str, Any] | None) -> bool:
        if not row or row.get("status") != "active":
            return False
        cookies = row.get("cookies") or {}
        device = row.get("device") or {}
        if not (cookies.get("ttwid") and cookies.get("UIFID_TEMP")):
            return False
        if not device.get("verified") or not str(device.get("webid") or "").isdigit():
            return False
        created = int(device.get("verified_at") or device.get("created_at") or 0)
        return int(time.time()) - created < GUEST_TTL

    async def _bootstrap_locked(self, *, force: bool = False) -> None:
        """在已持有 _identity_lock 的前提下重建游客身份。"""
        if self._guest and self._guest.get("device", {}).get("verified") and not force:
            return
        # 允许管理员在设置中提供现成的游客 Cookie（guest_cookie 仅在浏览器引导不可用时使用）
        manual = await self.db.get_setting("douyin_guest_cookie", "")
        cookies: dict[str, str] = {}
        source = "browser"
        if isinstance(manual, str) and "UIFID_TEMP=" in manual and "ttwid=" in manual:
            cookies = _parse_cookie_header(manual)
            source = "manual"
        if not cookies.get("UIFID_TEMP"):
            cookies = await bootstrap_guest_cookies()
        cookies.setdefault("s_v_web_id", sv_web_id())
        cookies["msToken"] = random_ms_token(128)
        uifid = cookies.get("UIFID_TEMP") or cookies.get("UIFID") or ""
        if not uifid:
            raise GuestBootstrapError("未取得抖音游客 UIFID_TEMP，无法初始化游客身份")
        device = {
            "webid": fake_webid(19),
            "uifid": uifid,
            "verified": False,
            "created_at": int(time.time()),
            "ua": self.ua,
            "source": source,
        }
        await self.db.save_identity("douyin", "guest", cookies, device, label=f"游客身份（{source}）", status="active")
        self._guest = {"cookies": cookies, "device": device}

    async def _verify_identity(self, guest: dict[str, Any]) -> dict[str, Any]:
        """用 query/user 换取服务端绑定 webid；这是游客身份真正可用的最后一步。"""
        async with self._verify_lock:
            if guest.get("device", {}).get("verified"):
                return guest
            data = await self._signed_get_identity(
                guest, "/aweme/v1/web/query/user", [("publish_video_strategy_type", "2")],
                host="www.douyin.com", referer=f"{WWW}/discover", live=False,
                response_bytes=False, timeout=15.0,
            )
            wid = str((data or {}).get("id") or "")
            if not wid.isdigit():
                raise GuestBootstrapError("抖音游客身份校验失败：query/user 未返回有效 webid")
            guest["device"]["webid"] = wid
            guest["device"]["verified"] = True
            guest["device"]["verified_at"] = int(time.time())
            await self.db.save_identity("douyin", "guest", guest["cookies"], guest["device"], label="自动维护游客身份", status="active")
            self._guest = guest
            if self.bus:
                self.bus.publish("identity.updated", platform="douyin", kind="guest")
            return guest

    async def ensure_guest(self, *, force: bool = False) -> dict[str, Any]:
        async with self._identity_lock:
            if self._guest and self._guest.get("device", {}).get("verified") and not force:
                return self._guest
            row = None if force else await self.db.get_identity("douyin", "guest")
            if not force and self._identity_valid(row):
                self._guest = {"cookies": row["cookies"], "device": row["device"]}
                return self._guest
            # 复用尚未验证的新引导结果，避免并发重复启动浏览器
            if not force and self._guest and not self._guest.get("device", {}).get("verified") and self._guest.get("device", {}).get("created_at", 0) > time.time() - 60:
                guest = self._guest
            else:
                await self._bootstrap_locked(force=force)
                guest = self._guest
        return await self._verify_identity(guest)  # type: ignore[arg-type]

    async def refresh_guest(self) -> dict[str, Any]:
        self._guest = None
        return await self.ensure_guest(force=True)

    async def _login_cookie(self) -> str:
        if self._login_cookie_header is not None:
            return self._login_cookie_header
        self._login_cookie_header = ""
        if getattr(self.settings, "cookie_mode", "guest_first") == "guest_only":
            return ""
        row = await self.db.get_identity("douyin", "login")
        if row and row.get("status") == "active":
            cookies = row.get("cookies") or {}
            self._login_cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items() if v)
        return self._login_cookie_header

    def clear_login_cache(self) -> None:
        self._login_cookie_header = None

    async def cookie_header(self, guest: dict[str, Any] | None = None, *, prefer_login: bool = False, live: bool = False) -> str:
        guest = guest or await self.ensure_guest()
        cookies = dict(guest["cookies"])
        if live:
            for k, v in LIVE_GUARD_COOKIES.items():
                cookies.setdefault(k, v)
        header = "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v)
        if prefer_login and getattr(self.settings, "cookie_mode", "guest_first") != "guest_only":
            login = await self._login_cookie()
            if login:
                header = header + "; " + login
        return header

    # ------------------------------------------------------------------ 请求
    def _headers(self, referer: str, cookie: str, uifid: str, *, live: bool = False) -> dict[str, str]:
        headers = {
            "accept": "application/json, text/plain, */*",
            "accept-language": ACCEPT_LANG,
            "user-agent": self.ua,
            "referer": referer,
            "uifid": uifid,
            "cookie": cookie,
            "sec-ch-ua": SEC_CH_UA,
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-site",
        }
        if live:
            headers["origin"] = LIVE
            headers["x-secsdk-csrf-token"] = "DOWNGRADE"
            headers["bd-ticket-guard-ree-public-key"] = LIVE_GUARD_PUBLIC_KEY
            headers["bd-ticket-guard-version"] = "2"
            headers["bd-ticket-guard-web-version"] = "2"
            headers["bd-ticket-guard-web-sign-type"] = "0"
        return headers

    def _map_error(self, status_code: int, message: str) -> StreamKeeperError:
        codes = self.rules.get("error_codes") or {}
        if status_code in set(codes.get("need_captcha") or []):
            return NeedCaptchaError(f"抖音触发验证码校验：{message}", detail={"upstream_status": status_code})
        if status_code in set(codes.get("risk_control") or []):
            if status_code == 2483:
                return NeedLoginError("该内容需要登录后访问（游客态受限）", detail={"upstream_status": status_code})
            return RiskControlError(f"抖音风控拦截（{status_code}）：{message}", detail={"upstream_status": status_code})
        if status_code in set(codes.get("not_found") or []):
            return NotFoundError(f"作品或直播间不存在：{message}", detail={"upstream_status": status_code})
        return PlatformError(f"抖音接口返回异常（{status_code}）：{message}", detail={"upstream_status": status_code})

    async def _signed_get_identity(
        self,
        guest: dict[str, Any],
        path_or_url: str,
        fields: list[tuple[str, Any]],
        *,
        host: str = "www.douyin.com",
        referer: str = f"{WWW}/",
        live: bool = False,
        prefer_login: bool = False,
        response_bytes: bool = False,
        timeout: float | None = None,
    ) -> Any:
        base = LIVE if host == "live.douyin.com" else WWW
        url_path = path_or_url
        if path_or_url.startswith("http"):
            parsed = urlparse(path_or_url)
            base = f"{parsed.scheme}://{parsed.netloc}"
            url_path = parsed.path
        device = guest["device"]
        uifid = str(device.get("uifid") or "")
        pairs: list[tuple[str, Any]] = []
        if live:
            pairs = list(fields)
        else:
            web = _web_params()
            pairs = [*web[:3], *fields, *web[3:]]
            seen = {k for k, _ in pairs}
            extra = [
                ("webid", str(device.get("webid") or fake_webid(19))),
                ("uifid", uifid),
                ("verifyFp", guest["cookies"].get("s_v_web_id") or "verify_"),
                ("fp", guest["cookies"].get("s_v_web_id") or "verify_"),
                ("msToken", random_ms_token(128)),
            ]
            pairs.extend((k, v) for k, v in extra if k not in seen)
        query_for_sign = "&".join(f"{k}={encode_strict(v)}" for k, v in pairs)
        abogus = self._abogus.sign(query_for_sign, "", host)
        pairs.append(("a_bogus", abogus))
        raw_query = "&".join(f"{k}={encode_strict(v)}" for k, v in pairs)
        url = signed_url(f"{base}{url_path}", raw_query, uifid) if not live else f"{base}{url_path}?{raw_query}"
        cookie = await self.cookie_header(guest, prefer_login=prefer_login, live=live)
        headers = self._headers(referer, cookie, uifid, live=live)
        if live and response_bytes:
            headers["accept"] = "application/x-protobuf"
        client = await self._client()
        res = await client.get(url, headers=headers, timeout=timeout or self.settings.request_timeout)

        if res.status_code == 429:
            cd = self.limiter.failure("douyin", "HTTP 429", risk=True, retry_after=_parse_retry_after(res.headers.get("retry-after")))
            await self.db.add_risk_event("douyin", "http_429", "HTTP 429", {"path": url_path, "cooldown": cd})
            if self.bus:
                self.bus.publish("risk", platform="douyin", kind="rate_limited", message="HTTP 429")
            raise RiskControlError(f"抖音接口限流（429），冷却 {cd:.0f}s", detail={"cooldown_s": cd})
        if res.status_code == 403:
            body = res.text[:300] if not response_bytes else ""
            if "ArgusSecurityPlugin" in body or "Uifid" in body or "Signature" in body or "Blocked" in body:
                raise RiskControlError(
                    "抖音游客身份被校验拒绝，将自动刷新游客身份", code="GUEST_REJECTED",
                    detail={"argus": True, "body": body[:120]}, retryable=True,
                )
            raise PlatformError(f"抖音接口 HTTP 403", detail={"http_status": 403})
        if res.status_code >= 500:
            raise PlatformError(f"抖音接口 HTTP {res.status_code}", retryable=True)
        if res.status_code >= 400:
            raise PlatformError(f"抖音接口 HTTP {res.status_code}", detail={"http_status": res.status_code})
        if response_bytes:
            if not res.content:
                raise PlatformError("抖音直播弹幕接口返回空数据", retryable=True)
            return res.content
        if not res.content:
            raise PlatformError("抖音返回空响应（游客身份可能失效）", retryable=True, detail={"empty": True})
        try:
            data = res.json()
        except Exception as exc:
            raise PlatformError("抖音返回非 JSON 数据", retryable=True) from exc
        if isinstance(data, dict):
            sc = int(data.get("status_code") or 0)
            if sc != 0:
                err = self._map_error(sc, str(data.get("status_msg") or f"status_code {sc}"))
                if isinstance(err, RiskControlError):
                    cd = self.limiter.failure("douyin", str(sc), risk=True)
                    err.detail["cooldown_s"] = cd
                    await self.db.add_risk_event("douyin", "risk_code", err.message, {"code": sc, "path": url_path, "cooldown": cd})
                    await self.db.mark_identity_used("douyin", "guest", ok=False, cooldown_s=cd)
                    if self.bus:
                        self.bus.publish("risk", platform="douyin", kind="risk_code", message=err.message)
                raise err
        return data

    async def signed_get(
        self,
        path_or_url: str,
        fields: list[tuple[str, Any]],
        *,
        host: str = "www.douyin.com",
        referer: str = f"{WWW}/",
        live: bool = False,
        prefer_login: bool = False,
        response_bytes: bool = False,
        timeout: float | None = None,
        retries: int = 1,
    ) -> Any:
        last_exc: Exception | None = None
        refreshed = False
        for attempt in range(max(1, retries + 1)):
            await self.limiter.acquire("douyin")
            async with self.gate.semaphore("douyin"):
                try:
                    guest = await self.ensure_guest()
                    data = await self._signed_get_identity(
                        guest, path_or_url, fields, host=host, referer=referer, live=live,
                        prefer_login=prefer_login, response_bytes=response_bytes, timeout=timeout,
                    )
                    self.limiter.success("douyin")
                    await self.db.mark_identity_used("douyin", "guest", ok=True)
                    return data
                except (RiskControlError, NeedCaptchaError) as exc:
                    last_exc = exc
                    # 游客身份失效 / 空响应：重建一次游客身份（浏览器引导），其他风控直接进入冷却
                    identity_problem = isinstance(exc, RiskControlError) and (exc.detail.get("argus") or exc.code == "GUEST_REJECTED")
                    if identity_problem and not refreshed and attempt == 0:
                        refreshed = True
                        logger.warning("抖音游客身份被拒绝，正在重新引导：%s", exc.message)
                        try:
                            await self.refresh_guest()
                            continue
                        except Exception as refresh_exc:
                            last_exc = refresh_exc
                            break
                    if isinstance(exc, RiskControlError) and not exc.detail.get("cooldown_s"):
                        cd = self.limiter.failure("douyin", exc.message, risk=True)
                        exc.detail["cooldown_s"] = cd
                    break
                except (NeedLoginError, NotFoundError) as exc:
                    last_exc = exc
                    break
                except PlatformError as exc:
                    last_exc = exc
                    if exc.detail.get("empty") and not refreshed and attempt == 0:
                        refreshed = True
                        try:
                            await self.refresh_guest()
                            continue
                        except Exception as refresh_exc:
                            last_exc = refresh_exc
                            break
                    self.limiter.failure("douyin", exc.message, risk=False)
                    if attempt >= max(0, retries):
                        break
                    await asyncio.sleep(0.5 * (attempt + 1))
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = PlatformError(f"抖音网络异常：{exc.__class__.__name__}", retryable=True)
                    self.limiter.failure("douyin", str(exc), risk=False)
                    if attempt >= max(0, retries):
                        break
                    await asyncio.sleep(0.6 * (attempt + 1))
                except StreamKeeperError as exc:
                    last_exc = exc
                    break
                except Exception as exc:
                    last_exc = exc
                    break
        if isinstance(last_exc, StreamKeeperError):
            raise last_exc
        raise PlatformError(f"抖音请求失败：{last_exc or '未知错误'}", retryable=True)

    async def resolve_live_web_rid(self, reflow_url: str = "", room_id: str = "") -> str:
        """把 App 直播分享链接中的 room_id 解析为对外直播间号 web_rid（游客可访问）。

        v.douyin.com 直播短链 → webcast.amemv.com/douyin/webcast/reflow/<room_id>，移动端页面内嵌
        owner.webRid；live_enter 接口需要 web_rid，因此在此做一次轻量解析并缓存。
        """
        rid = re.sub(r"\D", "", str(room_id or ""))
        url = reflow_url.strip() if reflow_url and reflow_url.startswith("http") else (f"https://webcast.amemv.com/douyin/webcast/reflow/{rid}" if rid else "")
        if not url or not rid and "reflow/" not in url:
            return ""
        if not rid:
            m = re.search(r"/reflow/(\d+)", url)
            rid = m.group(1) if m else ""
        key = f"dy:reflow:{rid or url}"
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("live") or 300)

        async def _load() -> str:
            mobile_ua = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                         "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
            client = await self._client()
            await self.limiter.acquire("douyin")
            async with self.gate.semaphore("douyin"):
                try:
                    res = await client.get(url, headers={
                        "user-agent": mobile_ua, "accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                        "accept-language": "zh-CN,zh;q=0.9",
                    }, follow_redirects=True, timeout=12.0)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    self.limiter.failure("douyin", str(exc), risk=False)
                    raise PlatformError(f"抖音直播分享页网络异常：{exc.__class__.__name__}", retryable=True) from exc
            if res.status_code >= 400:
                raise PlatformError(f"抖音直播分享页 HTTP {res.status_code}", retryable=True)
            text = res.text or ""
            # 页面为 RSC 流式转义 JSON，字段形如 \"webRid\":\"511980830409\"
            cands = re.findall(r'webRid\\*"\s*:\s*\\*"(\d{5,15})\\*"', text)
            if not cands:
                cands = re.findall(r'web_rid\\*"\s*:\s*\\*"(\d{5,15})\\*"', text)
            if not cands:
                self.limiter.failure("douyin", "reflow webRid not found", risk=False)
                raise PlatformError("未能从抖音直播分享页解析直播间号", retryable=True)
            self.limiter.success("douyin")
            return cands[0]

        return await self._cache.get_or_load(key, ttl, _load)

    async def expand_short_url(self, url: str) -> str:
        allowed = self.rules.get("hosts") or []
        if not host_allowed(url, allowed):
            raise StreamKeeperError("仅允许展开抖音域名的短链", code="UNSUPPORTED_URL")
        key = f"dy:short:{url}"
        ttl = float((self.rules.get("cache_ttl_s") or {}).get("short_url") or 1800)
        return await self._cache.get_or_load(key, ttl, lambda: self._expand_short_uncached(url, allowed))

    async def _expand_short_uncached(self, url: str, allowed: list[str]) -> str:
        current = url
        client = await self._client()
        for _ in range(5):
            await self.limiter.acquire("douyin")
            async with self.gate.semaphore("douyin"):
                try:
                    res = await client.get(
                        current,
                        headers={
                            "user-agent": self.ua,
                            "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                            "accept-language": "zh-CN,zh;q=0.9",
                        },
                        timeout=10.0,
                    )
                except Exception:
                    return current
            loc = res.headers.get("location")
            if 300 <= res.status_code < 400 and loc:
                nxt = urljoin(current, loc)
                if not host_allowed(nxt, allowed):
                    return current
                current = nxt
                continue
            body = res.text[:200000] if res.status_code < 500 else ""
            m = re.search(r"https?://(?:www\.)?(?:douyin|iesdouyin)\.com/[^\s\"'<>]+", body)
            if m and m.group(0) != current:
                current = m.group(0)
                continue
            break
        return current


def _parse_cookie_header(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in re.split(r";\s*|\n+", raw.strip()):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        if k and k not in {"Path", "Domain", "Expires", "Max-Age", "SameSite", "Secure", "HttpOnly"}:
            out[k] = v.strip()
    return out