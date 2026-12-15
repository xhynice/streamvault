"""访问密码与会话签名。

- 密码以 PBKDF2-HMAC-SHA256 加盐哈希保存在本地 SQLite 的 settings 表，不落明文；
- 登录后签发 HttpOnly Cookie（HMAC-SHA256 签名，带过期时间），刷新页面与 SSE/媒体请求共享同一会话；
- 默认密码 ``streamvault``（可用 STREAMKEEPER_ACCESS_PASSWORD 在首次启动前覆盖），首次登录后建议在设置页修改；
- 登录尝试按来源 IP 做内存滑动窗口限流，连续失败触发锁定，密码校验使用常量时间比较。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any

logger = logging.getLogger(__name__)

COOKIE_NAME = "sv_session"
DEFAULT_PASSWORD = "streamvault"
PBKDF2_ITERATIONS = 200_000


def hash_password(password: str, *, salt: bytes | None = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.urlsafe_b64encode(salt).decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(digest).decode("ascii").rstrip("="),
    )


def verify_password_hash(password: str, encoded: str) -> bool:
    try:
        algo, iters, salt_b64, digest_b64 = encoded.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64 + "=" * (-len(salt_b64) % 4))
        expected = base64.urlsafe_b64decode(digest_b64 + "=" * (-len(digest_b64) % 4))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class AuthManager:
    def __init__(self, settings: Any, db: Any) -> None:
        self.settings = settings
        self.db = db
        self.secret = ""
        self.password_hash = ""
        self.password_is_default = True
        self._attempts: dict[str, dict[str, float]] = {}

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.settings, "auth_enabled", True))

    async def init(self) -> None:
        secret = await self.db.get_setting("auth_secret", "")
        if not isinstance(secret, str) or len(secret) < 24:
            secret = secrets.token_urlsafe(32)
            await self.db.set_setting("auth_secret", secret)
        self.secret = secret
        stored = await self.db.get_setting("auth_password_hash", "")
        if not isinstance(stored, str) or not stored.startswith("pbkdf2_sha256$"):
            initial = getattr(self.settings, "access_password", None) or DEFAULT_PASSWORD
            stored = hash_password(str(initial))
            await self.db.set_setting("auth_password_hash", stored)
            await self.db.set_setting("auth_password_is_default", str(initial) == DEFAULT_PASSWORD)
        self.password_hash = stored
        self.password_is_default = bool(await self.db.get_setting("auth_password_is_default", False))

    # ------------------------------------------------------------------ 登录限流
    def _client_key(self, ip: str) -> str:
        return ip or "unknown"

    def check_locked(self, ip: str) -> float:
        st = self._attempts.get(self._client_key(ip))
        if not st:
            return 0.0
        now = time.monotonic()
        if st.get("lock_until", 0) > now:
            return st["lock_until"] - now
        if now - st.get("window_start", 0) > 300:
            self._attempts.pop(self._client_key(ip), None)
        return 0.0

    def _note_failure(self, ip: str) -> None:
        key = self._client_key(ip)
        now = time.monotonic()
        st = self._attempts.setdefault(key, {"failures": 0, "window_start": now, "lock_until": 0})
        if now - st.get("window_start", now) > 300:
            st.update({"failures": 0, "window_start": now})
        st["failures"] = st.get("failures", 0) + 1
        if st["failures"] >= 5:
            st["lock_until"] = now + min(900.0, 60.0 * (2 ** (min(st["failures"], 10) - 5)))

    def _note_success(self, ip: str) -> None:
        self._attempts.pop(self._client_key(ip), None)

    # ------------------------------------------------------------------ 会话签名
    def _sign(self, payload: str) -> str:
        return hmac.new(self.secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def issue_token(self, now: float | None = None) -> str:
        now = now if now is not None else time.time()
        exp = int(now + max(1, int(getattr(self.settings, "auth_session_days", 7))) * 86400)
        nonce = secrets.token_urlsafe(12)
        payload = f"{exp}.{nonce}"
        return f"{payload}.{self._sign(payload)}"

    def verify_token(self, token: str | None, now: float | None = None) -> bool:
        if not token or not self.enabled:
            return not self.enabled
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_s, nonce, sig = parts
        try:
            exp = int(exp_s)
        except ValueError:
            return False
        if exp < (now if now is not None else time.time()):
            return False
        expected = self._sign(f"{exp_s}.{nonce}")
        return hmac.compare_digest(sig, expected)

    def is_authenticated(self, token: str | None) -> bool:
        if not self.enabled:
            return True
        return self.verify_token(token)

    async def login(self, password: str, *, ip: str = "") -> tuple[bool, str, float]:
        """返回 (成功, 错误码, 锁定剩余秒数)。"""
        if not self.enabled:
            return True, "", 0.0
        locked = self.check_locked(ip)
        if locked > 0:
            return False, "AUTH_LOCKED", locked
        if not isinstance(password, str) or not verify_password_hash(password, self.password_hash):
            self._note_failure(ip)
            return False, "BAD_PASSWORD", self.check_locked(ip)
        self._note_success(ip)
        return True, "", 0.0

    async def change_password(self, current: str, new: str) -> tuple[bool, str]:
        if not verify_password_hash(current, self.password_hash):
            return False, "当前密码不正确"
        if not isinstance(new, str) or len(new) < 6:
            return False, "新密码至少需要 6 位"
        if len(new) > 128:
            return False, "新密码过长"
        if new == current:
            return False, "新密码不能与当前密码相同"
        self.password_hash = hash_password(new)
        await self.db.set_setting("auth_password_hash", self.password_hash)
        self.password_is_default = False
        await self.db.set_setting("auth_password_is_default", False)
        # 修改密码后轮换会话密钥，使其他设备上的旧会话立即失效
        self.secret = secrets.token_urlsafe(32)
        await self.db.set_setting("auth_secret", self.secret)
        return True, ""

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "password_is_default": self.password_is_default if self.enabled else False,
            "session_days": int(getattr(self.settings, "auth_session_days", 7)),
        }