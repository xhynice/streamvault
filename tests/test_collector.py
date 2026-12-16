from __future__ import annotations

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
