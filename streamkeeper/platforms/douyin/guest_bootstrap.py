"""抖音游客身份引导。

2026-12-16 实测结论：
- 仅注册 ttwid + 随机 UIFID 会被 Argus 以 `Validate Error` 或空响应拒绝；
- 真正可用的 UIFID_TEMP 由抖音页面脚本生成，且还需通过 `/aweme/v1/web/query/user` 换取会话绑定的 webid；
- 因此默认使用一次无头浏览器引导（仅首次/过期时执行，结果缓存到 SQLite 数天），后续所有请求
  都由纯 Python 签名客户端完成，不依赖浏览器常驻。

如果运行环境没有 Chromium/Playwright，也可以在“设置 → 游客身份”里粘贴浏览器游客 Cookie，
或在首次失败时得到明确的操作提示。
"""
from __future__ import annotations

import logging
import os
import shutil
import time
from typing import Any

from streamkeeper.core.errors import PlatformError, RiskControlError
from streamkeeper.platforms.douyin.signer import PROFILE_UA

logger = logging.getLogger(__name__)


class GuestBootstrapError(PlatformError):
    code = "GUEST_BOOTSTRAP_FAILED"


def _chromium_candidates() -> list[str | None]:
    cands: list[str | None] = []
    env = os.environ.get("STREAMKEEPER_CHROMIUM_BIN")
    if env:
        cands.append(env)
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome"):
        p = shutil.which(name)
        if p and p not in cands:
            cands.append(p)
    # 常见容器路径
    for p in ("/usr/local/bin/chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
        if os.path.exists(p) and p not in cands:
            cands.append(p)
    cands.append(None)  # 交给 Playwright 默认浏览器
    return cands


def _bootstrap_sync(timeout_s: float = 35.0) -> dict[str, str]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - 取决于部署环境
        raise GuestBootstrapError(
            "抖音游客身份初始化需要 Playwright：请执行 `pip install playwright && playwright install chromium`，"
            "或前往设置粘贴游客 Cookie"
        ) from exc

    last_exc: Exception | None = None
    for executable in _chromium_candidates():
        browser = None
        pw = None
        try:
            pw = sync_playwright().start()
            kwargs: dict[str, Any] = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio"],
            }
            if executable:
                kwargs["executable_path"] = executable
            browser = pw.chromium.launch(**kwargs)
            ctx = browser.new_context(
                user_agent=PROFILE_UA,
                viewport={"width": 1440, "height": 900},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
            )
            page = ctx.new_page()
            try:
                page.goto("https://www.douyin.com/?recommend=1", wait_until="domcontentloaded", timeout=30000)
            except Exception as exc:
                logger.debug("抖音首页导航超时/失败（继续等待 Cookie）：%s", exc)
            deadline = time.time() + timeout_s
            cookies: dict[str, str] = {}
            while time.time() < deadline:
                raw = ctx.cookies()
                cookies = {}
                for c in raw:
                    name = c.get("name") or ""
                    domain = c.get("domain") or ""
                    if not name or "douyin.com" not in domain:
                        continue
                    if c.get("expires") and c["expires"] > 0 and c["expires"] < time.time():
                        continue
                    cookies[name] = c.get("value") or ""
                if cookies.get("UIFID_TEMP") and cookies.get("ttwid"):
                    break
                page.wait_for_timeout(600)
            if not (cookies.get("UIFID_TEMP") and cookies.get("ttwid")):
                raise GuestBootstrapError("等待抖音游客 UIFID_TEMP 超时（页面可能触发验证码或网络不通）")
            return cookies
        except Exception as exc:
            last_exc = exc
            logger.debug("尝试 Chromium %s 引导失败：%s", executable or "playwright-default", exc)
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
            try:
                if pw is not None:
                    pw.stop()
            except Exception:
                pass
    raise GuestBootstrapError(f"浏览器游客身份引导失败：{last_exc}")


async def bootstrap_guest_cookies(timeout_s: float = 35.0) -> dict[str, str]:
    import asyncio

    return await asyncio.to_thread(_bootstrap_sync, timeout_s)