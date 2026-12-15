from __future__ import annotations

from streamkeeper.platforms.kuaishou.danmaku import (
    KuaishouFeedDecoder,
    _field_bytes,
    _field_varint,
    build_enter_frame,
    build_heartbeat_frame,
    decode_fields,
)


def _user(uid: str, name: str) -> bytes:
    return _field_bytes(1, uid) + _field_bytes(2, name)


def test_control_frames_have_expected_envelope():
    enter = build_enter_frame("tok+123", "CY-live-1", reconnect=2, page_id="p1")
    fields = decode_fields(enter)
    assert fields[1][0] == 200  # payloadType CSWebEnterRoom
    inner = decode_fields(fields[3][0])
    assert inner[1][0] == b"tok+123"
    assert inner[2][0] == b"CY-live-1"
    assert inner[3][0] == 2
    hb = build_heartbeat_frame(1700000000)
    hf = decode_fields(hb)
    assert hf[1][0] == 1 and decode_fields(hf[3][0])[1][0] == 1700000000


def test_decode_feed_classifies_and_deduplicates_by_value():
    dec = KuaishouFeedDecoder("room-1")
    chat = _field_bytes(1, "c1") + _field_bytes(2, _user("u1", "小明")) + _field_bytes(3, "主播好") + _field_varint(9, 1700000000123)
    gift = (_field_bytes(1, "g1") + _field_bytes(2, _user("u2", "土豪")) + _field_varint(3, 1700000000)
            + _field_varint(4, 42) + _field_varint(7, 2) + _field_varint(8, 3))
    like = _field_bytes(1, "l1") + _field_bytes(2, _user("u3", "路人"))
    notice = _field_bytes(1, "n1") + _field_bytes(2, _user("", "")) + _field_varint(3, 1700000000) + _field_bytes(4, "欢迎来到直播间")
    share = _field_bytes(1, "s1") + _field_bytes(2, _user("u4", "分享者")) + _field_varint(3, 1700000000)
    combo = _field_bytes(1, "c2") + _field_bytes(2, "666") + _field_varint(3, 5)
    payload = (_field_bytes(1, "1280") + _field_bytes(2, "999") + _field_bytes(6, "cur-1")
               + _field_bytes(5, chat) + _field_bytes(7, combo) + _field_bytes(8, like)
               + _field_bytes(9, gift) + _field_bytes(11, notice) + _field_bytes(12, share))
    events = dec.decode_feed(payload)
    cats = [e["category"] for e in events]
    assert cats.count("chat") == 2
    for expected in ("stats", "like", "gift", "notice", "social"):
        assert expected in cats
    chat_ev = next(e for e in events if e["category"] == "chat" and e["text"] == "主播好")
    assert chat_ev["event_id"] == "ks:comment:c1" and chat_ev["user_name"] == "小明"
    assert chat_ev["ts_ms"] == 1700000000123 and chat_ev["room_id"] == "room-1"
    gift_ev = next(e for e in events if e["category"] == "gift")
    assert "土豪" in gift_ev["text"] and "×6" in gift_ev["text"]  # combo 3 * batch 2
    # 统计只在变化时产生，重复帧不再刷屏
    again = dec.decode_feed(_field_bytes(1, "1280") + _field_bytes(2, "999"))
    assert again == []
    watching = dec.decode_watching(_field_bytes(2, "1280") + _field_varint(3, 0))
    assert watching == []
    watching = dec.decode_watching(_field_bytes(2, "1310"))
    assert len(watching) == 1 and watching[0]["category"] == "viewers" and "1310" in watching[0]["text"]
