from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from streamkeeper.core.models import CommentRecord, WorkRecord
from streamkeeper.platforms.base import CommentPage
from streamkeeper.core.rate_limit import EventBus
from streamkeeper.services.collector import CollectService


class FakeAdapter:
    def __init__(self):
        self.reply_calls = []

    async def fetch_work(self, target):
        return WorkRecord(platform="kuaishou", work_id="5259923052565676944", work_type="image",
                          desc="图文作品", author_id="author_uid_1", author_name="作者", cover_url="https://example.com/c.jpg",
                          media={"images": [{"index": 0, "url": "https://example.com/1.jpg"}, {"index": 1, "url": "https://example.com/2.jpg"}]},
                          stats={"digg": 7, "comment": 2})

    async def fetch_comment_page(self, work_id, cursor="", *, root_comment_id=""):
        if root_comment_id:
            self.reply_calls.append((work_id, root_comment_id, cursor))
            items = [CommentRecord(comment_id=f"{root_comment_id}_r{i}", work_id=work_id, level=2, text=f"回复{i}") for i in range(1, 5)]
            more = cursor == ""
            return CommentPage(items=items, next_cursor="p2" if more else "", has_more=more, total=5)
        items = [
            CommentRecord(comment_id="r1", work_id=work_id, level=1, text="一级1", reply_count=5),
            CommentRecord(comment_id="r2", work_id=work_id, level=1, text="一级2", reply_count=1),
            CommentRecord(comment_id="r3", work_id=work_id, level=1, text="一级3", reply_count=0),
        ]
        return CommentPage(items=items, next_cursor="", has_more=False, total=3)


class FakeRegistry:
    def __init__(self, adapter):
        self.adapter = adapter

    def get(self, platform):
        return self.adapter


async def _service(db, settings, adapter):
    rt = SimpleNamespace(settings=settings, db=db, bus=EventBus(),
                         registry=FakeRegistry(adapter), downloader=SimpleNamespace())
    return CollectService(rt)


async def test_comment_max_replies_is_strictly_truncated(db, settings):
    adapter = FakeAdapter()
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "kuaishou", "work_id": "5259923052565676944", "work_type": "image"})
    summary = await svc.collect_comments(
        "kuaishou", "5259923052565676944",
        {"max_comments": 2, "max_replies_per_comment": 2, "comment_pages": 2, "include_replies": True},
        enqueue_media=False, quiet=True,
    )
    # r1 只取前 2 条回复（接口一页返回 4 条），r2 只有 1 条回复
    assert summary["count"] == 5 and summary["roots"] == 2
    tree = await db.comment_tree("kuaishou", "5259923052565676944", root_limit=10, reply_limit=10)
    assert tree["root_total"] == 2 and tree["total"] == 5
    for item in tree["items"]:
        assert len(item["replies"]) <= 2
    assert len(adapter.reply_calls) == 2
    assert all(call[0] == "5259923052565676944" for call in adapter.reply_calls)


async def test_collect_work_canonicalizes_short_id_for_storage(db, settings):
    adapter = FakeAdapter()
    svc = await _service(db, settings, adapter)
    result = await svc.collect_work(
        "kuaishou", "3xmy6jghjywn8dq",
        {"download": False, "include_comments": False, "wait_downloads": False}, quiet=True,
    )
    assert result["work_id"] == "5259923052565676944" and result["work_type"] == "image"
    work = await db.get_work("kuaishou", "5259923052565676944")
    assert work and work["desc_text"] == "图文作品"
    assert Path(work["local_dir"]).name == "图文作品_5259923052565676944"
    assert Path(work["local_dir"]).parent.name == "作者_author_uid_1"
    assert Path(work["local_dir"]).parent.parent.name == "kuaishou"
    assert await db.get_work("kuaishou", "3xmy6jghjywn8dq") is None
    meta = svc.metadata_path_for_work(work)
    assert meta.exists() and "5259923052565676944" in meta.read_text(encoding="utf-8")
    assert meta.parent.name == "作者_author_uid_1"
    assert meta.stem == "图文作品_5259923052565676944"


async def test_work_dir_separates_platform_and_author(db, settings):
    adapter = FakeAdapter()
    svc = await _service(db, settings, adapter)
    d1 = svc.work_dir("douyin", "w1", author_id="u1", author_name="同名作者")
    d2 = svc.work_dir("douyin", "w2", author_id="u2", author_name="同名作者")
    d3 = svc.work_dir("kuaishou", "w1", author_id="u1", author_name="同名作者")
    assert d1.parent != d2.parent and d1.parent.name == "同名作者_u1" and d2.parent.name == "同名作者_u2"
    assert d3.parent.parent.name == "kuaishou" and d1.parent.parent.name == "douyin"
    assert svc.author_dir_name(author_id="", author_name="仅昵称") == "仅昵称"
    assert svc.author_dir_name(author_id="", author_name="") == "unknown_author"


def test_work_folder_name_uses_safe_title_and_stable_id(db, settings):
    adapter = FakeAdapter()
    import asyncio
    svc = asyncio.run(_service(db, settings, adapter))
    # 特殊字符/emoji/超长文案会被清理截断，但 ID 始终保留
    folder = svc.work_folder_name("123456", "一个人搬家/牛逼: 蓝犀牛\n🔥 超长" + "文" * 60)
    assert folder.endswith("_123456")
    assert "/" not in folder and ":" not in folder and "🔥" not in folder
    assert len(folder.rsplit("_", 1)[0]) <= 40
    # 空文案回退「无标题」，不同作品 ID 永不碰撞
    assert svc.work_folder_name("aweme_1", "") == "无标题_aweme_1"
    assert svc.work_folder_name("aweme_1", "同一文案") != svc.work_folder_name("aweme_2", "同一文案")


class _ReplyCaseAdapter:
    """可配置的二级回复测试适配器：支持回复短缺、分页、取消注入。"""

    def __init__(self, *, roots=1, reply_count=3, reply_pages=None, root_page_size=20, cancel_key=None):
        self.root_page_size = root_page_size
        self.roots = [
            CommentRecord(comment_id=f"r{i}", work_id="w1", level=1, text=f"一级{i}", reply_count=reply_count)
            for i in range(roots)
        ]
        self.reply_count = reply_count
        self.reply_pages = reply_pages if reply_pages is not None else [[f"r{i}_c{j}" for j in range(reply_count)] for i in range(roots)]
        self.cancel_key = cancel_key
        self.cancelled = False
        self.reply_calls = []
        self.root_calls = []

    async def fetch_comment_page(self, work_id, cursor="", *, root_comment_id=""):
        if not root_comment_id:
            self.root_calls.append(cursor)
            off = int(cursor.split(":")[1]) if cursor else 0
            batch = self.roots[off: off + self.root_page_size]
            nxt = f"p:{off + self.root_page_size}" if off + self.root_page_size < len(self.roots) else ""
            total = len(self.roots) * (1 + self.reply_count)
            return CommentPage(items=batch, next_cursor=nxt, has_more=bool(nxt), total=total)
        self.reply_calls.append((root_comment_id, cursor))
        if self.cancel_key == (root_comment_id, cursor) and not self.cancelled:
            self.cancelled = True
            raise asyncio.CancelledError()
        idx = int(root_comment_id[1:])
        pages = self.reply_pages[idx]
        off = int(cursor.split(":")[1]) if cursor else 0
        # 每页 2 条，便于验证跨页续采
        chunk = pages[off: off + 2]
        nxt = f"c:{off + 2}" if off + 2 < len(pages) else ""
        items = [CommentRecord(comment_id=cid, work_id=work_id, level=2, text="回复", root_id=root_comment_id)
                 for cid in chunk]
        return CommentPage(items=items, next_cursor=nxt, has_more=bool(nxt), total=len(pages))


async def test_comment_total_includes_replies_and_db_count_is_authoritative(db, settings):
    adapter = _ReplyCaseAdapter(roots=1, reply_count=3)
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "kuaishou", "work_id": "w1", "work_type": "video"})
    summary = await svc.collect_comments(
        "kuaishou", "w1",
        {"max_comments": 100, "max_replies_per_comment": 50, "comment_pages": 10},
        enqueue_media=False, quiet=True,
    )
    # 平台 total 含二级回复（1+3=4），不能再用一级评论数去和 total 比较
    assert summary["total"] == 4 and summary["roots"] == 1 and summary["count"] == 4
    assert summary["status"] == "completed" and summary["partial_reasons"] == []
    assert await db.scalar("SELECT COUNT(*) FROM comments WHERE work_id='w1'") == 4
    assert await db.get_collect_checkpoint("kuaishou", "w1", "comments") is None


async def test_comment_reply_shortfall_is_terminal_partial_without_checkpoint(db, settings):
    # 平台声明 5 条回复但接口只返回 2 条后明确结束：应标记部分采集一次，不无限重试，也不留断点
    adapter = _ReplyCaseAdapter(roots=1, reply_count=5, reply_pages=[["r0_c0", "r0_c1"]])
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "douyin", "work_id": "w1", "work_type": "video"})
    for _ in range(2):
        summary = await svc.collect_comments(
            "douyin", "w1",
            {"max_comments": 100, "max_replies_per_comment": 50, "comment_pages": 10},
            enqueue_media=False, quiet=True,
        )
        assert summary["status"] == "partial" and summary["count"] == 3
        assert summary["incomplete_replies"] == 1
        assert any("回复返回不足" in r for r in summary["partial_reasons"])
        assert await db.get_collect_checkpoint("douyin", "w1", "comments") is None
    assert len(adapter.reply_calls) == 2


async def test_comment_reply_limit_marks_truncated_not_resumable(db, settings):
    adapter = _ReplyCaseAdapter(roots=1, reply_count=5)
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "douyin", "work_id": "w1", "work_type": "video"})
    summary = await svc.collect_comments(
        "douyin", "w1",
        {"max_comments": 100, "max_replies_per_comment": 2, "comment_pages": 10},
        enqueue_media=False, quiet=True,
    )
    assert summary["status"] == "partial" and summary["count"] == 3 and summary["truncated"] is True
    assert any("单根回复上限" in r for r in summary["partial_reasons"])
    assert await db.get_collect_checkpoint("douyin", "w1", "comments") is None


async def test_comment_page_cut_keeps_cursor_and_resumes_after_limit_raised(db, settings):
    adapter = _ReplyCaseAdapter(roots=5, reply_count=0)
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "douyin", "work_id": "w1", "work_type": "video"})
    first = await svc.collect_comments(
        "douyin", "w1",
        {"max_comments": 2, "comment_pages": 10, "include_replies": False},
        enqueue_media=False, quiet=True,
    )
    assert first["status"] == "partial" and first["truncated"] is True and first["count"] == 2
    cp = await db.get_collect_checkpoint("douyin", "w1", "comments")
    assert cp and cp["cursor"] == "" and cp["roots_exhausted"] is False and len(cp["seen"]) == 2
    second = await svc.collect_comments(
        "douyin", "w1",
        {"max_comments": 10, "comment_pages": 10, "include_replies": False},
        enqueue_media=False, quiet=True,
    )
    assert second["status"] == "completed" and second["count"] == 5
    assert await db.scalar("SELECT COUNT(*) FROM comments WHERE work_id='w1'") == 5
    assert adapter.root_calls == ["", ""]
    assert await db.get_collect_checkpoint("douyin", "w1", "comments") is None


async def test_comment_resume_after_cancel_during_replies_does_not_skip_root_pages(db, settings):
    # 4 个根评论分两页，每根 3 条回复分两页；在 r0 的第二页回复拉取时被取消。
    adapter = _ReplyCaseAdapter(roots=4, reply_count=3, root_page_size=2, cancel_key=("r0", "c:2"))
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "douyin", "work_id": "w1", "work_type": "video"})
    try:
        await svc.collect_comments(
            "douyin", "w1",
            {"max_comments": 100, "max_replies_per_comment": 50, "comment_pages": 10, "reply_concurrency": 2},
            enqueue_media=False, quiet=True,
        )
        raise AssertionError("应当触发取消")
    except asyncio.CancelledError:
        pass
    cp = await db.get_collect_checkpoint("douyin", "w1", "comments")
    # 根评论第一页处理完后必须已经把游标推进到第二页，并记录结束标记为未走完
    assert cp and cp["cursor"] == "p:2" and cp["roots_exhausted"] is False and len(cp["seen"]) == 2
    assert "r0" in cp["pending"] and cp["reply_progress"]["r0"]["cursor"] == "c:2"
    adapter.reply_calls.clear()
    adapter.root_calls.clear()
    resumed = await svc.collect_comments(
        "douyin", "w1",
        {"max_comments": 100, "max_replies_per_comment": 50, "comment_pages": 10, "reply_concurrency": 2},
        enqueue_media=False, quiet=True,
    )
    assert resumed["status"] == "completed", resumed
    assert resumed["count"] == 4 + 4 * 3 and await db.scalar("SELECT COUNT(*) FROM comments WHERE work_id='w1'") == 16
    # 根评论从第二页继续（不重新拉第一页）；r0 从 c:2 续采（不重拉第一页 c:0）
    assert adapter.root_calls == ["p:2"]
    assert ("r0", "c:0") not in adapter.reply_calls and ("r0", "c:2") in adapter.reply_calls
    assert await db.get_collect_checkpoint("douyin", "w1", "comments") is None


async def test_comment_empty_work_is_completed(db, settings):
    adapter = _ReplyCaseAdapter(roots=0, reply_count=0)
    svc = await _service(db, settings, adapter)
    await db.upsert_work({"platform": "douyin", "work_id": "w1", "work_type": "video"})
    summary = await svc.collect_comments("douyin", "w1", {}, enqueue_media=False, quiet=True)
    assert summary["status"] == "completed" and summary["count"] == 0 and summary["roots"] == 0
