from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from streamkeeper.core.rate_limit import EventBus
from streamkeeper.services.live import LiveManager


def _room(**kwargs):
    base = {"anchor_id": "", "anchor_name": "", "title": "", "room_id": "", "is_live": True}
    base.update(kwargs)
    return SimpleNamespace(**base)


async def _manager(db, settings):
    rt = SimpleNamespace(settings=settings, db=db, bus=EventBus())
    return LiveManager(rt)


async def test_live_record_dir_uses_platform_author_and_room(db, settings):
    lm = await _manager(db, settings)
    douyin_room = _room(anchor_id="7609539882386261041", anchor_name="农村人", title="老百姓的好日子来了")
    target = lm.record_dir_for("douyin", "262145228438", "20261216_090000_1", douyin_room)
    assert target == settings.recordings_dir / "douyin" / "农村人_7609539882386261041" / "262145228438" / "20261216_090000_1"
    # 同一平台不同作者/跨平台隔离；同名作者不同稳定 ID 不冲突
    other = _room(anchor_id="author2", anchor_name="农村人")
    t2 = lm.record_dir_for("douyin", "111", "s1", other)
    t3 = lm.record_dir_for("kuaishou", "262145228438", "s1", douyin_room)
    assert t2.parent.parent.name == "农村人_author2"
    assert t2.parent.parent != target.parent.parent
    assert t3.parent.parent.parent.name == "kuaishou" and t3.parent.parent.name == target.parent.parent.name
    # 快手房间 anchor_id 可能等于 room_key，目录仍保持「作者_稳定ID / 直播间」
    ks_room = _room(anchor_id="3xzbrf7vijigxuk", anchor_name="暗区雨嫣（虚拟）")
    ks = lm.record_dir_for("kuaishou", "3xzbrf7vijigxuk", "s2", ks_room)
    assert ks == settings.recordings_dir / "kuaishou" / "暗区雨嫣虚拟_3xzbrf7vijigxuk" / "3xzbrf7vijigxuk" / "s2"
    # 无昵称时回退稳定 ID，无 anchor 时回退 room_id / room_key
    fallback = lm.record_dir_for("douyin", "r9", "s3", _room(room_id="rid99"))
    assert fallback.parent.parent.name == "r9_rid99" and fallback.parent.name == "r9"


async def test_ensure_session_record_dir_persists_author_based_path(db, settings):
    lm = await _manager(db, settings)
    sid = await db.create_live_session({"platform": "douyin", "room_key": "262145228438", "record_dir": ""})
    session = await db.get_live_session(sid)
    room = _room(anchor_id="7609539882386261041", anchor_name="农村人", title="老百姓的好日子来了")
    path = await lm._ensure_session_record_dir(session, room, None)
    assert path == settings.recordings_dir / "douyin" / "农村人_7609539882386261041" / "262145228438" / path.name
    assert path.is_dir()
    row = await db.get_live_session(sid)
    assert row["record_dir"] == str(path) and row["anchor_name"] == ""  # 目录解析不修改房间元数据本身
    # 再次调用保持同一会话目录，不创建新的空目录
    again = await lm._ensure_session_record_dir(session, room, path)
    assert again == path and len(list(path.parent.iterdir())) == 1


async def test_ensure_session_record_dir_keeps_legacy_dir_with_files_but_moves_empty(db, settings):
    lm = await _manager(db, settings)
    legacy_files = settings.recordings_dir / "douyin" / "262145228438" / "legacy_with_file"
    legacy_files.mkdir(parents=True, exist_ok=True)
    (legacy_files / "seg_old.ts").write_bytes(b"TS")
    sid = await db.create_live_session({"platform": "douyin", "room_key": "262145228438", "record_dir": str(legacy_files)})
    session = await db.get_live_session(sid)
    room = _room(anchor_id="7609539882386261041", anchor_name="农村人")
    kept = await lm._ensure_session_record_dir(session, room, Path(session["record_dir"]))
    assert kept == legacy_files and (legacy_files / "seg_old.ts").exists()

    empty_legacy = settings.recordings_dir / "douyin" / "262145228438" / "legacy_empty"
    empty_legacy.mkdir(parents=True, exist_ok=True)
    sid2 = await db.create_live_session({"platform": "douyin", "room_key": "262145228438", "record_dir": str(empty_legacy)})
    session2 = await db.get_live_session(sid2)
    moved = await lm._ensure_session_record_dir(session2, room, Path(session2["record_dir"]))
    assert moved != empty_legacy and not empty_legacy.exists()
    assert moved.parent.parent.name == "农村人_7609539882386261041"
    assert (await db.get_live_session(sid2))["record_dir"] == str(moved)