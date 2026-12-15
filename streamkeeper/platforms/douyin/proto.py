"""轻量 Protobuf wire 解码器（零依赖）。

只声明抖音直播弹幕需要的字段，未知字段安全跳过；单条消息损坏不会中断整条弹幕流。
相比引入完整 .proto 生成代码，这种 schema 驱动解码更容易随平台字段变化维护。
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

SCHEMAS: dict[str, dict[int, tuple[str, str, str | None, bool]]] = {
    "Response": {
        1: ("messages", "message", "Message", True),
        2: ("cursor", "string", None, False),
        4: ("now", "int", None, False),
        5: ("internal_ext", "string", None, False),
        8: ("heartbeat_duration", "int", None, False),
        9: ("need_ack", "bool", None, False),
    },
    "Message": {
        1: ("method", "string", None, False),
        2: ("payload", "bytes", None, False),
        3: ("msg_id", "int", None, False),
    },
    "Common": {
        1: ("method", "string", None, False),
        2: ("msg_id", "int", None, False),
        3: ("room_id", "int", None, False),
        4: ("create_time", "int", None, False),
        27: ("room_id_str", "string", None, False),
    },
    "Image": {1: ("url_list", "string", None, True)},
    "User": {
        1: ("id", "int", None, False),
        3: ("nickname", "string", None, False),
        9: ("avatar_thumb", "message", "Image", False),
    },
    "Text": {
        1: ("key", "string", None, False),
        2: ("default_pattern", "string", None, False),
    },
    "ChatMessage": {
        1: ("common", "message", "Common", False),
        2: ("user", "message", "User", False),
        3: ("content", "string", None, False),
    },
    "EmojiChatMessage": {
        1: ("common", "message", "Common", False),
        2: ("user", "message", "User", False),
        4: ("emoji_content", "message", "Text", False),
        5: ("default_content", "string", None, False),
    },
    "GiftStruct": {
        1: ("image", "message", "Image", False),
        12: ("diamond_count", "int", None, False),
        16: ("name", "string", None, False),
    },
    "GiftMessage": {
        1: ("common", "message", "Common", False),
        2: ("gift_id", "int", None, False),
        5: ("repeat_count", "int", None, False),
        7: ("user", "message", "User", False),
        15: ("gift", "message", "GiftStruct", False),
        29: ("total_count", "int", None, False),
    },
    "MemberMessage": {
        1: ("common", "message", "Common", False),
        2: ("user", "message", "User", False),
        3: ("member_count", "int", None, False),
        10: ("action", "int", None, False),
        12: ("user_id", "int", None, False),
    },
    "LikeMessage": {
        1: ("common", "message", "Common", False),
        2: ("count", "int", None, False),
        3: ("total", "int", None, False),
        5: ("user", "message", "User", False),
    },
    "Contributor": {
        1: ("score", "int", None, False),
        2: ("user", "message", "User", False),
        3: ("rank", "int", None, False),
    },
    "RoomUserSeqMessage": {
        1: ("common", "message", "Common", False),
        2: ("ranks", "message", "Contributor", True),
        3: ("total", "int", None, False),
        7: ("total_user", "int", None, False),
        8: ("total_user_str", "string", None, False),
    },
    "RoomStatsMessage": {
        1: ("common", "message", "Common", False),
        2: ("display_short", "string", None, False),
        3: ("display_middle", "string", None, False),
        5: ("display_value", "int", None, False),
    },
    "ControlMessage": {
        1: ("common", "message", "Common", False),
        2: ("action", "int", None, False),
        3: ("tips", "string", None, False),
    },
    "RoomMessage": {
        1: ("common", "message", "Common", False),
        2: ("content", "string", None, False),
    },
    "SocialMessage": {
        1: ("common", "message", "Common", False),
        2: ("user", "message", "User", False),
        3: ("share_type", "int", None, False),
        4: ("action", "int", None, False),
        5: ("share_target", "string", None, False),
    },
}

METHOD_MAP = {
    "ChatMessage": "ChatMessage",
    "EmojiChatMessage": "EmojiChatMessage",
    "GiftMessage": "GiftMessage",
    "MemberMessage": "MemberMessage",
    "LikeMessage": "LikeMessage",
    "RoomUserSeqMessage": "RoomUserSeqMessage",
    "RoomStatsMessage": "RoomStatsMessage",
    "ControlMessage": "ControlMessage",
    "RoomMessage": "RoomMessage",
    "SocialMessage": "SocialMessage",
}


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    n = len(buf)
    while pos < n and shift < 70:
        b = buf[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not (b & 0x80):
            return value, pos
        shift += 7
    return value, pos


def _skip(buf: bytes, pos: int, wire: int) -> int:
    if wire == 0:
        return _read_varint(buf, pos)[1]
    if wire == 1:
        return pos + 8
    if wire == 2:
        length, pos = _read_varint(buf, pos)
        return pos + length
    if wire == 5:
        return pos + 4
    return len(buf)


def decode(buf: bytes, schema_name: str) -> dict[str, Any] | None:
    schema = SCHEMAS.get(schema_name)
    if not schema:
        return None
    out: dict[str, Any] = {}
    pos = 0
    n = len(buf)
    while pos < n:
        try:
            tag, pos = _read_varint(buf, pos)
        except Exception:
            break
        field = tag >> 3
        wire = tag & 7
        if field == 0:
            break
        spec = schema.get(field)
        if spec is None:
            nxt = _skip(buf, pos, wire)
            if nxt <= pos:
                break
            pos = nxt
            continue
        name, typ, sub, repeated = spec
        if typ in {"int", "bool"}:
            if wire != 0:
                pos = _skip(buf, pos, wire)
                continue
            v, pos = _read_varint(buf, pos)
            value: Any = bool(v) if typ == "bool" else v
        elif typ in {"string", "bytes", "message"}:
            if wire != 2:
                pos = _skip(buf, pos, wire)
                continue
            length, pos = _read_varint(buf, pos)
            end = min(pos + length, n)
            chunk = buf[pos:end]
            pos = end
            if typ == "string":
                value = chunk.decode("utf-8", "replace")
            elif typ == "bytes":
                value = chunk
            else:
                value = decode(chunk, sub or "") if sub else None
        else:
            pos = _skip(buf, pos, wire)
            continue
        if repeated:
            out.setdefault(name, []).append(value)
        else:
            out[name] = value
    return out


def _avatar(user: dict[str, Any] | None) -> str:
    if not user:
        return ""
    urls = (user.get("avatar_thumb") or {}).get("url_list") or []
    return urls[0] if urls else ""


def _to_event(method: str, obj: dict[str, Any], *, msg_key: str, room_id: str, fallback_ts: int) -> dict[str, Any] | None:
    common = obj.get("common") or {}
    ts = int(common.get("create_time") or 0) * 1000 or fallback_ts
    user = obj.get("user") or {}
    user_id = str(user.get("id") or "")
    nickname = str(user.get("nickname") or "观众")
    base = {"event_id": msg_key, "ts_ms": ts, "user_id": user_id, "user_name": nickname}
    if method == "ChatMessage":
        return {**base, "category": "chat", "text": str(obj.get("content") or ""), "payload": {"method": method, "avatar": _avatar(user)}}
    if method == "EmojiChatMessage":
        pattern = str((obj.get("emoji_content") or {}).get("default_pattern") or "")
        text = str(obj.get("default_content") or pattern or "[表情]")
        return {**base, "category": "chat", "text": text, "payload": {"method": method, "emoji": True, "pattern": pattern, "avatar": _avatar(user)}}
    if method == "GiftMessage":
        gift = obj.get("gift") or {}
        count = int(obj.get("repeat_count") or obj.get("total_count") or 1)
        return {
            **base, "category": "gift", "text": f"送出 {gift.get('name') or '礼物'} ×{count}",
            "payload": {"method": method, "gift_id": obj.get("gift_id"), "gift": gift.get("name") or "礼物", "count": count, "diamond": gift.get("diamond_count") or 0, "avatar": _avatar(user)},
        }
    if method == "MemberMessage":
        return {
            **base, "category": "enter", "text": f"{nickname} 进入直播间",
            "payload": {"method": method, "action": obj.get("action"), "member_count": obj.get("member_count") or 0, "avatar": _avatar(user)},
        }
    if method == "LikeMessage":
        count = int(obj.get("count") or 1)
        return {
            **base, "category": "like", "text": f"{nickname} 点赞 ×{count}",
            "payload": {"method": method, "count": count, "total": obj.get("total") or 0, "avatar": _avatar(user)},
        }
    if method == "RoomUserSeqMessage":
        ranks = [
            {"user": str((r.get("user") or {}).get("nickname") or ""), "score": r.get("score") or 0}
            for r in (obj.get("ranks") or [])[:3]
        ]
        total = int(obj.get("total_user") or obj.get("total") or 0)
        return {
            **base, "category": "viewers", "user_name": "", "text": f"在线观众 {total}",
            "payload": {"method": method, "total": total, "total_str": obj.get("total_user_str") or "", "ranks": ranks},
        }
    if method == "RoomStatsMessage":
        online = str(obj.get("display_middle") or obj.get("display_short") or "")
        return {
            **base, "category": "stats", "user_name": "", "text": f"直播数据：{online or obj.get('display_value') or ''}",
            "payload": {"method": method, "online": online, "total": obj.get("display_value") or 0},
        }
    if method == "ControlMessage":
        text = str(obj.get("tips") or "直播控制消息")
        return {**base, "category": "control", "user_name": "", "text": text, "payload": {"method": method, "action": obj.get("action")}}
    if method == "RoomMessage":
        return {**base, "category": "notice", "user_name": "", "text": str(obj.get("content") or ""), "payload": {"method": method}}
    if method == "SocialMessage":
        return {
            **base, "category": "social", "text": f"{nickname} 分享了直播间",
            "payload": {"method": method, "action": obj.get("action"), "share_type": obj.get("share_type"), "target": obj.get("share_target") or "", "avatar": _avatar(user)},
        }
    return None


def decode_live_response(buf: bytes, *, room_id: str = "", fallback_ts: int | None = None) -> dict[str, Any]:
    """解码 im/fetch 的 Response；返回可直接入库的事件、游标与心跳。"""
    now_ms = fallback_ts or int(time.time() * 1000)
    res = decode(buf, "Response") or {}
    events: list[dict[str, Any]] = []
    unknown = 0
    for idx, m in enumerate(res.get("messages") or []):
        method = str(m.get("method") or "").replace("Webcast", "")
        schema = METHOD_MAP.get(method)
        payload = m.get("payload")
        if not schema or not isinstance(payload, (bytes, bytearray)):
            unknown += 1
            continue
        obj = decode(bytes(payload), schema)
        if not obj:
            unknown += 1
            continue
        msg_id = str(m.get("msg_id") or ((obj.get("common") or {}).get("msg_id")) or "")
        msg_key = msg_id or hashlib.sha1(f"{method}:{idx}:{payload[:48]!r}:{now_ms}".encode()).hexdigest()[:20]
        try:
            ev = _to_event(method, obj, msg_key=msg_key, room_id=room_id, fallback_ts=now_ms)
        except Exception:
            ev = None
        if ev:
            events.append(ev)
        else:
            unknown += 1
    return {
        "events": events,
        "cursor": str(res.get("cursor") or ""),
        "internal_ext": str(res.get("internal_ext") or ""),
        "heartbeat": int(res.get("heartbeat_duration") or 0),
        "need_ack": bool(res.get("need_ack")),
        "now": int(res.get("now") or 0),
        "unknown_count": unknown,
    }


def encode_varint(value: int) -> bytes:
    out = bytearray()
    value = int(value)
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_string_field(field_no: int, value: str) -> bytes:
    raw = value.encode("utf-8")
    return encode_varint((field_no << 3) | 2) + encode_varint(len(raw)) + raw


def encode_uint_field(field_no: int, value: int) -> bytes:
    return encode_varint(field_no << 3) + encode_varint(value)