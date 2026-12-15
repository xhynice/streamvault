from __future__ import annotations

import json
import sqlite3

from streamkeeper.db.database import Database


async def test_old_database_migrates_kind_and_monitor_tables(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE subscriptions (id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, account_key TEXT NOT NULL, "
        "account_name TEXT DEFAULT '', avatar TEXT DEFAULT '', url TEXT DEFAULT '', interval_sec INTEGER DEFAULT 900, "
        "options_json TEXT DEFAULT '{}', enabled INTEGER DEFAULT 1, last_checked_at INTEGER DEFAULT 0, last_work_at INTEGER DEFAULT 0, "
        "last_cursor TEXT DEFAULT '{}', last_status TEXT DEFAULT 'idle', last_error TEXT DEFAULT '', new_count INTEGER DEFAULT 0, "
        "created_at INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0)"
    )
    conn.execute("INSERT INTO subscriptions(platform,account_key,account_name,url,created_at,updated_at) VALUES('douyin','legacy','旧订阅','https://www.douyin.com/user/legacy',1,1)")
    conn.commit()
    conn.close()
    db = Database(path)
    await db.init()
    try:
        cols = {r["name"] for r in await db.fetchall("PRAGMA table_info(subscriptions)")}
        assert "kind" in cols
        sub = await db.get_subscription(1)
        assert sub and sub["kind"] == "user"
        new_id = await db.create_subscription(platform="kuaishou", kind="work", account_key="work:1", account_name="作品", url="https://x", options={"a": 1})
        assert new_id > 1
        assert (await db.get_subscription(new_id))["kind"] == "work"
        assert await db.add_monitor_event(new_id, "kuaishou", "work", "comment:1", "新增评论", {"id": "1"}) is True
        assert await db.add_monitor_event(new_id, "kuaishou", "work", "comment:1", "重复", {}) is False
        events = await db.list_monitor_events(new_id)
        assert len(events) == 1 and events[0]["payload"]["id"] == "1"
        assert len(await db.recent_monitor_events()) == 1
        await db.save_collect_checkpoint("kuaishou", "w1", "comments", {"cursor": "p2", "seen": ["a"]})
        cp = await db.get_collect_checkpoint("kuaishou", "w1", "comments")
        assert cp and cp["cursor"] == "p2" and cp["seen"] == ["a"]
        await db.delete_collect_checkpoint("kuaishou", "w1", "comments")
        assert await db.get_collect_checkpoint("kuaishou", "w1", "comments") is None
    finally:
        await db.close()


def test_douyin_reflow_share_link_is_recognized_as_live():
    from pathlib import Path
    from streamkeeper.platforms.douyin.adapter import DouyinAdapter
    rules = json.loads((Path(__file__).resolve().parents[1] / "streamkeeper/platforms/rules/douyin.json").read_text())
    ad = object.__new__(DouyinAdapter)
    ad.rules = rules
    url = "https://webcast.amemv.com/douyin/webcast/reflow/7719002874805488411?u_code=x&sec_user_id=y"
    t = ad.match_url(url)
    assert t is not None and t.kind == "live" and t.target_id == "7719002874805488411"
    assert t.extra.get("live_room_id") == "7719002874805488411"
    assert ad.match_url("https://live.douyin.com/511980830409").target_id == "511980830409"
    assert ad.match_url("https://www.douyin.com/video/7718642300533259962").kind == "work"
