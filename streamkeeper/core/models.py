from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse

_SAFE_RE = re.compile(r"[^\w\u4e00-\u9fff.\- ]+", re.UNICODE)


def clean_url(value: str, *, max_len: int = 4096) -> str:
    text = (value or "").strip().strip("<>\"'")
    text = text.rstrip("，。,.!?！？;；)）]】")
    return text[:max_len]


def host_allowed(url: str, allowed: list[str] | tuple[str, ...]) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except Exception:
        return False
    return any(host == h or host.endswith("." + h) for h in allowed)


def safe_filename(value: str, *, fallback: str = "untitled", max_len: int = 64) -> str:
    """生成跨平台安全文件名（保留中文，避免路径穿越和控制字符）。"""
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = text.replace("#", " ").replace("/", " ").replace("\\", " ")
    text = _SAFE_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .-")
    if not text:
        text = fallback
    # 按 Unicode 码点截断，避免切断 emoji
    return "".join(list(text)[:max_len]).strip() or fallback


def author_dir_name(*, author_id: str = "", author_name: str = "", author_unique_id: str = "") -> str:
    """按作者归档目录名：优先「作者昵称_稳定ID」，同名作者不冲突，无昵称时退化到稳定 ID。"""
    name = safe_filename(author_name, fallback="", max_len=40) if str(author_name or "").strip() else ""
    stable_raw = str(author_id or author_unique_id or "").strip()
    stable = safe_filename(stable_raw, fallback="", max_len=32) if stable_raw else ""
    if name and stable:
        return name if stable.lower() in name.lower() else f"{name}_{stable}"
    return name or stable or "unknown_author"


def to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def now_ms() -> int:
    return int(time.time() * 1000)


def now_s() -> int:
    return int(time.time())


def human_size(num: int | float | None) -> str:
    n = float(num or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


@dataclass(slots=True)
class MediaItem:
    url: str
    quality: str = "origin"
    label: str = "原画"
    media_type: str = "video"
    width: int = 0
    height: int = 0
    bitrate: int = 0
    codec: str = ""
    watermark: bool = False
    video_id: str = ""
    size_bytes: int = 0
    headers: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CommentRecord:
    comment_id: str
    work_id: str
    root_id: str = ""
    parent_id: str = ""
    level: int = 1
    user_id: str = ""
    user_name: str = ""
    user_avatar: str = ""
    text: str = ""
    emoji: list[str] = field(default_factory=list)
    sticker_url: str = ""
    images: list[dict[str, Any]] = field(default_factory=list)
    like_count: int = 0
    reply_count: int = 0
    ip_label: str = ""
    is_author: bool = False
    create_time: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class WorkRecord:
    platform: str
    work_id: str
    work_type: str = "video"
    desc: str = ""
    author_id: str = ""
    author_name: str = ""
    author_avatar: str = ""
    author_sec_uid: str = ""
    author_unique_id: str = ""
    cover_url: str = ""
    duration_ms: int = 0
    create_time: int = 0
    share_url: str = ""
    stats: dict[str, Any] = field(default_factory=dict)
    media: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LiveRoomRecord:
    platform: str
    room_key: str
    room_id: str = ""
    title: str = ""
    anchor_id: str = ""
    anchor_name: str = ""
    anchor_avatar: str = ""
    cover_url: str = ""
    is_live: bool = False
    status: str = "unknown"
    online_count: int = 0
    like_count: int = 0
    total_viewers: str = ""
    streams: list[MediaItem] = field(default_factory=list)
    danmaku_available: bool = True
    danmaku_note: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["streams"] = [s.as_dict() if isinstance(s, MediaItem) else s for s in self.streams]
        return data


@dataclass(slots=True)
class ResolvedTarget:
    platform: str
    kind: str  # work | user | live | unknown
    target_id: str
    url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)