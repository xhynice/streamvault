from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from streamkeeper.core.models import CommentRecord, LiveRoomRecord, ResolvedTarget, WorkRecord


@dataclass(slots=True)
class CommentPage:
    items: list[CommentRecord] = field(default_factory=list)
    next_cursor: str = ""
    has_more: bool = False
    total: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class UserPostsPage:
    author: dict[str, Any] = field(default_factory=dict)
    items: list[WorkRecord] = field(default_factory=list)
    next_cursor: str = ""
    has_more: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DanmakuPollResult:
    events: list[dict[str, Any]] = field(default_factory=list)
    cursor: dict[str, Any] = field(default_factory=dict)
    room: LiveRoomRecord | None = None
    heartbeat: int = 0
    note: str = ""


class DanmakuPoller(ABC):
    """平台弹幕游标轮询器。状态全部可序列化，服务重启后可从上次 cursor 续接。"""

    @abstractmethod
    async def poll(self, cursor: dict[str, Any]) -> DanmakuPollResult:
        raise NotImplementedError


class PlatformAdapter(ABC):
    """平台适配器接口。

    新增平台只需实现以下方法并注册到 registry；任务引擎、下载器、订阅器和 API 层无需改动。
    平台规则（端点、限额、错误码、字段路径）放在 rules/<platform>.json，可在运行时热更新。
    """

    name: str = ""
    label: str = ""
    rules: dict[str, Any]

    def __init__(self, *, settings: Any, db: Any, limiter: Any, gate: Any, bus: Any, rules: dict[str, Any]):
        self.settings = settings
        self.db = db
        self.limiter = limiter
        self.gate = gate
        self.bus = bus
        self.rules = rules

    @abstractmethod
    def match_url(self, url: str) -> ResolvedTarget | None:
        raise NotImplementedError

    async def expand_url(self, url: str) -> str:
        """短链展开；默认原样返回。"""
        return url

    async def resolve(self, url: str) -> ResolvedTarget:
        from streamkeeper.core.errors import UnsupportedUrlError

        text = (url or "").strip()
        direct = self.match_url(text)
        if direct:
            return direct
        expanded = await self.expand_url(text)
        target = self.match_url(expanded)
        if target:
            target.extra.setdefault("expanded_url", expanded)
            return target
        raise UnsupportedUrlError(f"无法识别的 {self.label} 链接：{text[:80]}")

    @abstractmethod
    async def fetch_work(self, target: ResolvedTarget) -> WorkRecord:
        raise NotImplementedError

    @abstractmethod
    async def fetch_comment_page(self, work_id: str, cursor: str = "", *, root_comment_id: str = "") -> CommentPage:
        raise NotImplementedError

    async def fetch_user_posts(self, account_key: str, cursor: str = "") -> UserPostsPage:
        raise NotImplementedError

    async def fetch_live_room(self, room_key: str, *, need_streams: bool = True) -> LiveRoomRecord:
        raise NotImplementedError

    def make_danmaku_poller(self, session: dict[str, Any]) -> DanmakuPoller | None:
        return None

    def capabilities(self) -> dict[str, Any]:
        return dict(self.rules.get("capabilities") or {})

    def quality_plan(self, streams: list[Any], requested: str = "best") -> Any:
        """从候选流里选目标画质：best 按规则顺序取最高，否则尽量精确匹配。"""
        if not streams:
            return None
        if requested in {"", "best", "auto"}:
            return streams[0]
        for s in streams:
            if getattr(s, "quality", "") == requested or getattr(s, "label", "") == requested:
                return s
        return streams[0]