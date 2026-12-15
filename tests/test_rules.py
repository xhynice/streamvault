from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from streamkeeper.core.errors import StreamKeeperError
from streamkeeper.core.rate_limit import EventBus
from streamkeeper.platforms.rules import RuleStore, checksum, deep_merge, validate_rule


async def test_rule_apply_callback_and_persistence(db):
    bus = EventBus()
    store = RuleStore(db, bus=bus)
    await store.init()
    assert set(store.builtin_platforms()) >= {"douyin", "kuaishou"}
    seen = []
    store.on_change(lambda platform, rule: seen.append((platform, rule["limits"].get("comment_page_size"))))
    old = store.get("douyin")["limits"].get("comment_page_size")
    res = await store.apply("douyin", {"limits": {"comment_page_size": 33}}, replace=False)
    assert res["changed"] is True and seen == [("douyin", 33)]
    assert store.get("douyin")["limits"]["comment_page_size"] == 33
    row = await db.get_rule("douyin")
    assert row["source"] == "api" and row["content"]["limits"]["comment_page_size"] == 33

    # 新实例初始化时优先加载已持久化的热更新规则
    store2 = RuleStore(db)
    await store2.init()
    assert store2.get("douyin")["limits"]["comment_page_size"] == 33

    await store2.reload_builtin("douyin")
    assert store2.get("douyin")["limits"].get("comment_page_size") == old
    assert (await db.get_rule("douyin"))["source"] == "builtin"


async def test_rule_validation_and_noop(db):
    store = RuleStore(db)
    await store.init()
    with pytest.raises(StreamKeeperError):
        await store.apply("douyin", {"version": ""}, replace=True)
    with pytest.raises(StreamKeeperError):
        validate_rule({"platform": "x"})
    unchanged = await store.apply("douyin", store.get("douyin"), replace=True)
    assert unchanged["changed"] is False
    assert deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 9}}) == {"a": {"b": 9, "c": 2}}
    assert len(checksum({"a": 1})) == 64


async def test_sync_remote_rule(db):
    store = RuleStore(db)
    await store.init()
    remote = json.loads(json.dumps(store.get("douyin")))
    remote["version"] = "2099.1.1"
    remote["limits"]["comment_page_size"] = 17

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"douyin": remote}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = await store.sync_remote(f"http://127.0.0.1:{server.server_port}/rules.json")
    finally:
        server.shutdown()
    assert result["applied"][0]["changed"] is True
    assert store.get("douyin")["version"] == "2099.1.1"
    assert store.get("douyin")["limits"]["comment_page_size"] == 17
