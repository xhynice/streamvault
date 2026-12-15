"""快手直播弹幕 WebSocket 客户端与纯 Python protobuf 解码。

实测链路（2026-12-16）：
1. 移动端分享页（v.m.chenzhongtech.com / livev.m.chenzhongtech.com）会携带 shareToken 等参数；
2. 以游客 did 调用 `/rest/k/live/byUser` 返回 `token`、`liveStream.liveStreamId` 与 `webSocketAddresses`；
3. 连接 WebSocket 后发送 `SocketMessage(payloadType=200, payload=CSWebEnterRoom)` 进房；
4. 服务端推送 `SC_FEED_PUSH(310)`，解出评论、礼物、点赞、分享、系统公告；`SC_LIVE_WATCHING_LIST(340)`
   提供在线人数/观众列表；心跳为 `CS_HEARTBEAT(1)`。

协议不依赖任何第三方 protobuf 生成代码，字段号来自当前线上 Web 端 schema，平台改版时只需更新
`streamkeeper/platforms/kuaishou/danmaku.py` 的字段映射或本规则文件中的端点。
"""
from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import json
import logging
import secrets
import time
from typing import Any

from streamkeeper.core.errors import OfflineError, PlatformError, RiskControlError
from streamkeeper.platforms.base import DanmakuPollResult, DanmakuPoller

logger = logging.getLogger(__name__)

MUA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
       "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

PAYLOAD_CS_HEARTBEAT = 1
PAYLOAD_SC_HEARTBEAT_ACK = 101
PAYLOAD_SC_ERROR = 103
PAYLOAD_CS_ENTER_ROOM = 200
PAYLOAD_SC_ENTER_ROOM_ACK = 300
PAYLOAD_SC_FEED_PUSH = 310
PAYLOAD_SC_LIVE_WATCHING_LIST = 340


# ------------------------------------------------------------------ 最小 protobuf 编解码
def _encode_varint(value: int) -> bytes:
    value = int(value)
    if value < 0:
        value &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _field_varint(field: int, value: int) -> bytes:
    return _encode_varint(field << 3) + _encode_varint(value)


def _field_bytes(field: int, value: bytes | str) -> bytes:
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _encode_varint((field << 3) | 2) + _encode_varint(len(value)) + value


def decode_fields(data: bytes) -> dict[int, list[Any]]:
    """把 protobuf wire bytes 解成 {field_no: [值...]}；varint 为 int，length-delimited 为 bytes。"""
    out: dict[int, list[Any]] = {}
    i = 0
    n = len(data)
    while i < n:
        key = 0
        shift = 0
        while True:
            if i >= n:
                return out
            c = data[i]
            i += 1
            key |= (c & 0x7F) << shift
            if c < 0x80:
                break
            shift += 7
            if shift > 70:
                return out
        field = key >> 3
        wire = key & 7
        if field == 0:
            break
        if wire == 0:
            val = 0
            shift = 0
            while True:
                if i >= n:
                    return out
                c = data[i]
                i += 1
                val |= (c & 0x7F) << shift
                if c < 0x80:
                    break
                shift += 7
                if shift > 70:
                    return out
            out.setdefault(field, []).append(val)
        elif wire == 1:
            if i + 8 > n:
                break
            out.setdefault(field, []).append(data[i:i + 8])
            i += 8
        elif wire == 2:
            length = 0
            shift = 0
            while True:
                if i >= n:
                    return out
                c = data[i]
                i += 1
                length |= (c & 0x7F) << shift
                if c < 0x80:
                    break
                shift += 7
                if shift > 70:
                    return out
            if i + length > n:
                break
            out.setdefault(field, []).append(data[i:i + length])
            i += length
        elif wire == 5:
            if i + 4 > n:
                break
            out.setdefault(field, []).append(data[i:i + 4])
            i += 4
        else:
            break
    return out


def _first(fields: dict[int, list[Any]], field: int, default: Any = None) -> Any:
    vals = fields.get(field)
    return vals[0] if vals else default


def _text(data: Any) -> str:
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return str(data or "")


def _text_first(fields: dict[int, list[Any]], field: int, default: str = "") -> str:
    val = _first(fields, field)
    return _text(val) if val is not None else default


def _int_first(fields: dict[int, list[Any]], field: int, default: int = 0) -> int:
    val = _first(fields, field)
    try:
        return int(val) if val is not None else default
    except Exception:
        return default


def _as_dict_payload(fields: dict[int, list[Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, vals in fields.items():
        if not vals:
            continue
        val = vals[0]
        if isinstance(val, bytes):
            try:
                out[str(key)] = val.decode("utf-8")
            except Exception:
                out[str(key)] = val.hex()
        else:
            out[str(key)] = val
    return out


def _parse_user(raw: bytes | None) -> dict[str, str]:
    if not raw:
        return {"user_id": "", "user_name": "", "head_url": ""}
    f = decode_fields(raw)
    return {
        "user_id": _text_first(f, 1),
        "user_name": _text_first(f, 2),
        "head_url": _text_first(f, 3),
    }


def build_enter_frame(token: str, live_stream_id: str, reconnect: int = 0, page_id: str = "") -> bytes:
    payload = (
        _field_bytes(1, token)
        + _field_bytes(2, live_stream_id)
        + _field_varint(3, max(0, int(reconnect)))
        + _field_varint(4, 0)
        + _field_bytes(5, "web")
        + _field_bytes(7, page_id or secrets.token_hex(8))
    )
    return _field_varint(1, PAYLOAD_CS_ENTER_ROOM) + _field_bytes(3, payload)


def build_heartbeat_frame(ts: int | None = None) -> bytes:
    payload = _field_varint(1, int(ts if ts is not None else time.time()))
    return _field_varint(1, PAYLOAD_CS_HEARTBEAT) + _field_bytes(3, payload)


class KuaishouFeedDecoder:
    """将 SCWebFeedPush / SCWebLiveWatchingUsers payload 转换为统一事件结构。"""

    def __init__(self, room_id: str = "") -> None:
        self.room_id = room_id
        self.last_watching: int | None = None
        self.last_like: int | None = None
        self.last_viewers_at = 0.0

    def _event(self, category: str, event_id: str, user_id: str, user_name: str, text: str,
               ts_ms: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "platform": "kuaishou", "room_id": self.room_id, "event_id": event_id[:160],
            "category": category, "user_id": str(user_id or ""), "user_name": str(user_name or ""),
            "text": str(text or ""), "ts_ms": int(ts_ms or time.time() * 1000),
            "payload": payload or {},
        }

    def decode_feed(self, data: bytes) -> list[dict[str, Any]]:
        fields = decode_fields(data)
        now_ms = int(time.time() * 1000)
        events: list[dict[str, Any]] = []
        watching_text = _text_first(fields, 1)
        like_text = _text_first(fields, 2)
        cursor = _text_first(fields, 6)

        # 在线/点赞统计：只在值变化时记录一条，避免每帧重复刷屏
        if watching_text:
            try:
                watching = int(watching_text)
            except ValueError:
                watching = None
            if watching is not None and watching != self.last_watching:
                self.last_watching = watching
                events.append(self._event(
                    "stats", f"ks:stats:{now_ms}:{watching}:{like_text}", "", "系统",
                    f"在线 {watching}" + (f" · 点赞 {like_text}" if like_text else ""), now_ms,
                    {"watching": watching, "like_count": like_text, "cursor": cursor},
                ))
        self.last_like = like_text or self.last_like

        # 5: WebCommentFeed（id, user, content, ..., time）
        for raw in fields.get(5) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            user = _parse_user(_first(f, 2))
            cid = _text_first(f, 1)
            content = _text_first(f, 3)
            ts = _int_first(f, 9) or now_ms
            if ts < 10_000_000_000:
                ts *= 1000
            eid = f"ks:comment:{cid}" if cid else "ks:comment:" + hashlib.sha1(
                f"{user['user_id']}|{content}|{ts}".encode()).hexdigest()[:20]
            events.append(self._event("chat", eid, user["user_id"], user["user_name"], content, ts,
                                      {"head_url": user["head_url"], "show_type": _int_first(f, 7)}))
        # 7: WebComboCommentFeed（id, content, comboCount）
        for raw in fields.get(7) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            cid = _text_first(f, 1)
            content = _text_first(f, 2)
            combo = _int_first(f, 3, 1)
            eid = f"ks:combo:{cid}" if cid else "ks:combo:" + hashlib.sha1(f"{content}|{now_ms}".encode()).hexdigest()[:20]
            events.append(self._event("chat", eid, "", "", content or f"×{combo}", now_ms, {"combo_count": combo}))
        # 8: WebLikeFeed（id, user, sortRank）
        for raw in fields.get(8) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            user = _parse_user(_first(f, 2))
            cid = _text_first(f, 1)
            eid = f"ks:like:{cid}" if cid else "ks:like:" + hashlib.sha1(
                f"{user['user_id']}|{now_ms}".encode()).hexdigest()[:20]
            events.append(self._event("like", eid, user["user_id"], user["user_name"],
                                      f"{user['user_name'] or '观众'} 点赞了直播间", now_ms,
                                      {"head_url": user["head_url"]}))
        # 9: WebGiftFeed（id, user, time, giftId, ..., comboCount）
        for raw in fields.get(9) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            user = _parse_user(_first(f, 2))
            gid = _int_first(f, 4)
            combo = _int_first(f, 8, 1) or 1
            batch = _int_first(f, 7, 1) or 1
            merge_key = _text_first(f, 6)
            eid_raw = _text_first(f, 1) or merge_key
            ts = _int_first(f, 3) or now_ms
            if ts < 10_000_000_000:
                ts *= 1000
            eid = f"ks:gift:{eid_raw}" if eid_raw else "ks:gift:" + hashlib.sha1(
                f"{user['user_id']}|{gid}|{ts}".encode()).hexdigest()[:20]
            name = user["user_name"] or "观众"
            events.append(self._event("gift", eid, user["user_id"], user["user_name"],
                                      f"{name} 送出礼物 #{gid} ×{combo * batch}", ts,
                                      {"gift_id": gid, "combo_count": combo, "batch_size": batch, "head_url": user["head_url"]}))
        # 11: WebSystemNoticeFeed（id, user, time, content, ..., displayType）
        for raw in fields.get(11) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            user = _parse_user(_first(f, 2))
            cid = _text_first(f, 1)
            content = _text_first(f, 4)
            ts = _int_first(f, 3) or now_ms
            if ts < 10_000_000_000:
                ts *= 1000
            eid = f"ks:notice:{cid}" if cid else "ks:notice:" + hashlib.sha1(
                f"{content}|{ts}".encode()).hexdigest()[:20]
            events.append(self._event("notice", eid, user["user_id"], user["user_name"], content, ts,
                                      {"display_type": _int_first(f, 7)}))
        # 12: WebShareFeed（id, user, time, thirdPartyPlatform）
        for raw in fields.get(12) or []:
            if not isinstance(raw, bytes):
                continue
            f = decode_fields(raw)
            user = _parse_user(_first(f, 2))
            cid = _text_first(f, 1)
            ts = _int_first(f, 3) or now_ms
            if ts < 10_000_000_000:
                ts *= 1000
            eid = f"ks:share:{cid}" if cid else "ks:share:" + hashlib.sha1(
                f"{user['user_id']}|{ts}".encode()).hexdigest()[:20]
            events.append(self._event("social", eid, user["user_id"], user["user_name"],
                                      f"{user['user_name'] or '观众'} 分享了直播间", ts,
                                      {"third_party_platform": _int_first(f, 4), "head_url": user["head_url"]}))
        return events

    def decode_watching(self, data: bytes) -> list[dict[str, Any]]:
        fields = decode_fields(data)
        now_ms = int(time.time() * 1000)
        count_text = _text_first(fields, 2)
        events: list[dict[str, Any]] = []
        try:
            count = int(count_text) if count_text else None
        except ValueError:
            count = None
        if count is not None and count != self.last_watching:
            self.last_watching = count
            events.append(self._event("viewers", f"ks:viewers:{now_ms}:{count}", "", "系统",
                                      f"在线观众 {count}", now_ms,
                                      {"watching": count, "pending_duration": _int_first(fields, 3)}))
        return events


class KuaishouDanmakuPoller(DanmakuPoller):
    """一个直播会话复用一个长连接；poll() 每次最多阻塞 ~1s 收集新事件。"""

    def __init__(self, adapter: Any, session: dict[str, Any]) -> None:
        self.adapter = adapter
        self.client = adapter.client
        self.session = dict(session or {})
        self.room_key = str(self.session.get("room_key") or self.session.get("room_id") or "")
        self.room_id = str(self.session.get("room_id") or self.room_key)
        self.decoder = KuaishouFeedDecoder(self.room_id)
        self._ws: Any = None
        self._access: dict[str, Any] = {}
        self._last_heartbeat = 0.0
        self._read_window = float((adapter.rules.get("limits") or {}).get("danmaku_read_window_s") or 0.9)
        self._heartbeat_interval = 15.0
        self._reconnect = 0

    async def _connect(self, cursor: dict[str, Any]) -> None:
        await self.close()
        self._reconnect = int(cursor.get("reconnect") or self._reconnect or 0)
        access = await self.client.fetch_live_danmaku_access(self.room_key, url=self.session.get("url") or "")
        self._access = access
        token = access["token"]
        live_stream_id = access["live_stream_id"]
        addresses = access["web_socket_addresses"]
        if not addresses:
            raise PlatformError("快手弹幕服务未返回 WebSocket 地址", retryable=True)
        try:
            import websockets
        except Exception as exc:  # pragma: no cover
            raise PlatformError("缺少 websockets 依赖，请重新安装 requirements.txt", code="MISSING_WEBSOCKETS") from exc
        last_err: Exception | None = None
        for url in addresses[:3]:
            headers = {
                "User-Agent": MUA,
                "Origin": "https://live.kuaishou.com",
                "Referer": f"https://live.kuaishou.com/u/{self.room_key}",
                "Cookie": await self.client.cookie_header(),
            }
            try:
                try:
                    ws = await websockets.connect(
                        url, additional_headers=headers, open_timeout=12, close_timeout=3,
                        ping_interval=20, ping_timeout=20, max_size=None,
                    )
                except TypeError:
                    ws = await websockets.connect(
                        url, extra_headers=headers, open_timeout=12, close_timeout=3,
                        ping_interval=20, ping_timeout=20, max_size=None,
                    )
                self._ws = ws
                await ws.send(build_enter_frame(token, live_stream_id, self._reconnect, secrets.token_hex(8)))
                self._last_heartbeat = time.monotonic()
                if self._reconnect:
                    await self.client.db.add_risk_event("kuaishou", "danmaku_reconnect", "快手弹幕连接重连",
                                                        {"room_key": self.room_key, "reconnect": self._reconnect, "url": url})
                logger.info("快手弹幕已连接：room=%s liveStreamId=%s url=%s", self.room_key, live_stream_id, url)
                return
            except Exception as exc:
                last_err = exc
                continue
        raise PlatformError(f"快手弹幕 WebSocket 连接失败：{last_err}", retryable=True)

    async def close(self) -> None:
        ws, self._ws = self._ws, None
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.close()

    async def poll(self, cursor: dict[str, Any]) -> DanmakuPollResult:
        if self._ws is None:
            await self._connect(cursor)
        assert self._ws is not None
        now = time.monotonic()
        if now - self._last_heartbeat >= self._heartbeat_interval:
            await self._ws.send(build_heartbeat_frame())
            self._last_heartbeat = now
        events: list[dict[str, Any]] = []
        deadline = time.monotonic() + self._read_window
        note = ""
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    raw = await asyncio.wait_for(self._ws.recv(), timeout=min(remaining, 0.6))
                except asyncio.TimeoutError:
                    continue
                if isinstance(raw, str):
                    continue
                fields = decode_fields(raw)
                payload_type = _int_first(fields, 1)
                compression = _int_first(fields, 2, 1)
                payload = _first(fields, 3, b"")
                if not isinstance(payload, bytes):
                    continue
                if compression == 2:
                    try:
                        payload = gzip.decompress(payload)
                    except Exception:
                        continue
                elif compression == 3:
                    continue
                if payload_type == PAYLOAD_SC_FEED_PUSH:
                    events.extend(self.decoder.decode_feed(payload))
                elif payload_type == PAYLOAD_SC_LIVE_WATCHING_LIST:
                    events.extend(self.decoder.decode_watching(payload))
                elif payload_type == PAYLOAD_SC_ERROR:
                    ef = decode_fields(payload)
                    code = _int_first(ef, 1)
                    msg = _text_first(ef, 2) or "未知错误"
                    await self.close()
                    if "停止" in msg or "下播" in msg or code in {601, 602, 603}:
                        raise OfflineError(f"快手弹幕服务提示直播已结束：{msg}")
                    raise PlatformError(f"快手弹幕服务错误（{code}）：{msg}", retryable=True)
        except (OfflineError, PlatformError, RiskControlError):
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # 连接异常：释放并在下一次 poll 重连，游标中保存重连次数
            await self.close()
            self._reconnect += 1
            cursor["reconnect"] = self._reconnect
            raise PlatformError(f"快手弹幕连接中断，将自动重连：{exc.__class__.__name__}", retryable=True) from exc
        if self._ws is None:
            cursor["reconnect"] = self._reconnect
        new_cursor = {**cursor, "protocol": "kuaishou_ws", "reconnect": self._reconnect,
                      "last_ts_ms": int(time.time() * 1000)}
        return DanmakuPollResult(events=events, cursor=new_cursor, heartbeat=int(self._last_heartbeat),
                                 note=note)