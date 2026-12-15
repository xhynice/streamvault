from __future__ import annotations

from streamkeeper.db.database import now_ts


async def test_work_comment_upsert_canonical_work_id(db):
    await db.upsert_work({"platform": "kuaishou", "work_id": "5259923052565676944", "work_type": "video", "desc": "demo"})
    # 旧数据/短链 ID 归属的评论，在冲突更新时应迁移到真实作品 ID
    await db.upsert_comments("kuaishou", "3xmy6jghjywn8dq", [
        {"comment_id": "c1", "level": 1, "text": "root", "reply_count": 2},
        {"comment_id": "c2", "root_id": "c1", "level": 2, "text": "reply", "sticker_url": "https://x/s.gif"},
    ])
    await db.upsert_comments("kuaishou", "5259923052565676944", [
        {"comment_id": "c1", "level": 1, "text": "root-edited", "reply_count": 2},
        {"comment_id": "c2", "root_id": "c1", "level": 2, "text": "reply", "sticker_url": "https://x/s.gif"},
        {"comment_id": "c3", "level": 1, "text": "新评论", "images": [{"url": "https://x/i.jpg"}]},
    ])
    work = await db.get_work("kuaishou", "5259923052565676944")
    assert work["comments_count"] == 3
    tree = await db.comment_tree("kuaishou", "5259923052565676944", root_limit=10, reply_limit=10)
    assert tree["total"] == 3 and tree["root_total"] == 2
    root = next(i for i in tree["items"] if i["comment_id"] == "c1")
    assert root["text"] == "root-edited" and len(root["replies"]) == 1
    assert root["replies"][0]["sticker_url"] == "https://x/s.gif"
    stale = await db.comment_tree("kuaishou", "3xmy6jghjywn8dq")
    assert stale["total"] == 0 and stale["root_total"] == 0 and stale["items"] == []


async def test_download_queue_claim_and_task_actions(db):
    jid = await db.create_download(platform="douyin", source_url="https://example.com/v.mp4",
                                   target_path="/tmp/a.mp4", part_path="/tmp/a.mp4.part",
                                   work_id="w1", asset_type="video", priority=9)
    jobs = await db.next_download_jobs(limit=5)
    assert jobs and jobs[0]["id"] == jid
    assert await db.claim_download(jid) is True
    j = await db.get_download(jid)
    assert j["status"] == "downloading" and j["attempts"] == 1
    await db.update_download(jid, status="paused", downloaded_bytes=123)
    assert (await db.get_download(jid))["status"] == "paused"
    await db.update_download(jid, status="pending", attempts=0)
    assert any(x["id"] == jid for x in await db.next_download_jobs(limit=5))

    tid = await db.create_task("collect", "t", platform="douyin", payload={})
    assert await db.claim_task(tid) is True
    await db.update_task(tid, status="running", progress=20)
    await db.add_task_log(tid, "hello")
    assert (await db.list_task_logs(tid))[0]["message"] == "hello"
    r = await db.request_task_action(tid, "pause")
    assert r and r["status"] == "paused"
    r2 = await db.request_task_action(tid, "resume")
    assert r2 and r2["status"] == "pending"
    r3 = await db.request_task_action(tid, "cancel")
    assert r3 and r3["status"] == "cancelled"
    r4 = await db.request_task_action(tid, "retry")
    assert r4 and r4["status"] == "pending" and r4["attempts"] == 0


async def test_danmaku_categories_and_subscriptions(db):
    sid = await db.create_live_session({"platform": "douyin", "room_key": "1", "room_id": "r", "title": "L", "status": "live", "started_at": now_ts()})
    added = await db.add_danmaku(sid, [
        {"event_id": "e1", "ts_ms": 1000, "category": "chat", "user_name": "A", "text": "你好"},
        {"event_id": "e2", "ts_ms": 2000, "category": "viewers", "user_name": "", "text": "在线观众 10"},
        {"event_id": "e3", "ts_ms": 3000, "category": "chat", "user_name": "B", "text": "礼物刷起来"},
    ])
    assert added == 3
    assert await db.add_danmaku(sid, [{"event_id": "e1", "ts_ms": 1000, "category": "chat", "text": "dup"}]) == 0
    counts = await db.danmaku_category_counts(sid)
    assert counts == {"chat": 2, "viewers": 1}
    rows = await db.list_danmaku(sid, categories=["viewers"], limit=10)
    assert len(rows) == 1 and rows[0]["text"] == "在线观众 10"
    rows2 = await db.list_danmaku(sid, search="礼物", limit=10)
    assert len(rows2) == 1 and rows2[0]["user_name"] == "B"

    sub_id = await db.create_subscription(platform="douyin", account_key="sec1", account_name="作者", url="https://www.douyin.com/user/sec1", options={"download": False})
    sub = await db.get_subscription(sub_id)
    assert sub["enabled"] is True and sub["account_name"] == "作者"
    fresh = await db.record_subscription_works(sub_id, "douyin", ["a", "b", "a"])
    assert fresh == ["a", "b"]
    assert await db.record_subscription_works(sub_id, "douyin", ["b", "c"]) == ["c"]


async def test_restart_recovery_and_work_delete(db):
    tid = await db.create_task("collect", "运行中采集", platform="douyin", payload={})
    assert await db.claim_task(tid)
    await db.update_task(tid, status="running")
    lid = await db.create_task("live_record", "运行中直播", platform="douyin", payload={}, max_attempts=1)
    assert await db.claim_task(lid)
    await db.update_task(lid, status="running")
    await db.recover_tasks()
    t = await db.get_task(tid)
    assert t["status"] == "pending" and "自动恢复" in t["error"]
    live = await db.get_task(lid)
    assert live["status"] == "cancelled" and "直播任务已中断" in live["error"]

    await db.upsert_work({"platform": "douyin", "work_id": "wdel", "work_type": "video"})
    await db.upsert_comments("douyin", "wdel", [{"comment_id": "cd", "level": 1, "text": "x"}])
    await db.delete_work("douyin", "wdel")
    assert await db.get_work("douyin", "wdel") is None
    assert await db.scalar("SELECT COUNT(*) FROM comments WHERE platform='douyin' AND work_id='wdel'", default=0) == 0
