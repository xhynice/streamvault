from __future__ import annotations


class StreamKeeperError(Exception):
    """领域异常基类，API 层统一映射成可读错误。"""

    code = "STREAMKEEPER_ERROR"
    http_status = 400

    def __init__(self, message: str, *, code: str | None = None, detail: dict | None = None, retryable: bool = False):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.detail = detail or {}
        self.retryable = retryable


class PlatformError(StreamKeeperError):
    code = "PLATFORM_ERROR"
    http_status = 502


class RiskControlError(PlatformError):
    code = "RISK_CONTROL"
    http_status = 429

    def __init__(self, message: str = "平台风控拦截，已进入冷却", **kwargs):
        super().__init__(message, retryable=True, **kwargs)


class NeedLoginError(PlatformError):
    code = "NEED_LOGIN"
    http_status = 401


class NeedCaptchaError(PlatformError):
    code = "NEED_CAPTCHA"
    http_status = 409


class NotFoundError(PlatformError):
    code = "NOT_FOUND"
    http_status = 404


class OfflineError(PlatformError):
    code = "OFFLINE"
    http_status = 404


class UnsupportedUrlError(StreamKeeperError):
    code = "UNSUPPORTED_URL"
    http_status = 400


class CancelledError(StreamKeeperError):
    code = "CANCELLED"
    http_status = 409


class RateLimitExceeded(StreamKeeperError):
    code = "RATE_LIMITED"
    http_status = 429


class DownloadError(StreamKeeperError):
    code = "DOWNLOAD_ERROR"
    http_status = 502