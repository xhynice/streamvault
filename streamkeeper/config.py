"""应用配置。所有路径都从 data_dir 派生，测试时可通过环境变量隔离到临时目录。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STREAMKEEPER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "流藏 StreamVault"
    host: str = "0.0.0.0"
    port: int = 8000
    data_dir: Path = Field(default=Path("./data"))
    log_level: str = "INFO"

    # 游客优先：guest_first 只会在用户显式导入登录 Cookie 且游客态确实失败时使用登录态。
    cookie_mode: str = "guest_first"
    max_workers: int = 3
    platform_concurrency: int = 2
    download_concurrency: int = 3
    request_timeout: float = 20.0
    proxy: str | None = None

    default_quality: str = "best"
    segment_seconds: int = 10
    auto_convert: bool = False

    hf_token: str | None = None
    hf_bucket: str | None = None
    hf_auto_sync: bool = False
    hf_public_base_url: str | None = None

    # 访问密码（首次启动写入数据库哈希；默认 streamvault，建议登录后在设置页修改）
    auth_enabled: bool = True
    access_password: str = "streamvault"
    auth_session_days: int = 7
    auth_cookie_secure: bool = False

    # 直播录制默认参数：时长分段与单文件大小上限（MB，0 表示不限制）
    segment_max_mb: float = 0.0
    live_stall_seconds: float = 38.0
    task_stale_seconds: int = 7200

    # 运行维护：日志保留天数、任务日志保留数量
    maintenance_interval: float = 3600.0
    task_log_retention_days: int = 30
    log_file: str | None = None

    scheduler_interval: float = 20.0
    rules_sync_url: str | None = None
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"

    @field_validator("cookie_mode")
    @classmethod
    def _cookie_mode(cls, v: str) -> str:
        if v not in {"guest_first", "guest_only", "login_allowed"}:
            raise ValueError("cookie_mode 必须是 guest_first / guest_only / login_allowed")
        return v

    @property
    def db_path(self) -> Path:
        return self.data_dir / "streamkeeper.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def metadata_dir(self) -> Path:
        return self.data_dir / "metadata"

    @property
    def recordings_dir(self) -> Path:
        return self.data_dir / "recordings"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def temp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def ensure_dirs(self) -> None:
        for p in (
            self.data_dir,
            self.media_dir,
            self.metadata_dir,
            self.recordings_dir,
            self.exports_dir,
            self.temp_dir,
        ):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()