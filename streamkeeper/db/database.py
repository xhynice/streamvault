"""SQLite 数据访问层。

选择 SQLite 作为主存储的原因：
1. 评论、弹幕、任务、下载游标需要并发写入、去重、分页查询和断点恢复，纯文本文件做不到原子更新；
2. SQLite 单文件、零运维，WAL 模式下读写互不阻塞，适合本地/单机容器；
3. 作品元数据与评论同时导出 JSON 快照，保证数据可迁移、可审计，不把用户锁在数据库里。
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Iterable

import aiosqlite

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def now_ts() -> int:
    return int(time.time())


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _loads(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default if default is not None else {}
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default if default is not None else {}


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    async def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path, timeout=30.0)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA synchronous=NORMAL")
        await self._conn.execute("PRAGMA busy_timeout=30000")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        await self._conn.executescript(sql)
        # 兼容旧库：补充 subscriptions.kind 等增量字段（不破坏已有订阅）
        async with self._conn.execute("PRAGMA table_info(subscriptions)") as cur:
            cols = {r[1] for r in await cur.fetchall()}
        if "kind" not in cols:
            await self._conn.execute("ALTER TABLE subscriptions ADD COLUMN kind TEXT NOT NULL DEFAULT 'user'")
        await self._conn.execute(
            "INSERT INTO schema_meta(key,value) VALUES('schema_version','2') "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            try:
                await self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database 尚未初始化")
        return self._conn

    async def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        async with self._write_lock:
            cur = await self.conn.execute(sql, tuple(params))
            await self.conn.commit()
            return cur.lastrowid or 0

    async def execute_rowcount(self, sql: str, params: Iterable[Any] = ()) -> int:
        async with self._write_lock:
            cur = await self.conn.execute(sql, tuple(params))
            await self.conn.commit()
            return cur.rowcount or 0

    async def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        async with self._write_lock:
            await self.conn.executemany(sql, [tuple(r) for r in rows])
            await self.conn.commit()

    async def fetchone(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        async with self.conn.execute(sql, tuple(params)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def fetchall(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        async with self.conn.execute(sql, tuple(params)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def scalar(self, sql: str, params: Iterable[Any] = (), default: Any = None) -> Any:
        async with self.conn.execute(sql, tuple(params)) as cur:
            row = await cur.fetchone()
            return row[0] if row and row[0] is not None else default

    # ------------------------------------------------------------------ settings / kv
    async def get_setting(self, key: str, default: Any = None) -> Any:
        row = await self.fetchone("SELECT value FROM settings WHERE key=?", (key,))
        return _loads(row["value"], default) if row else default

    async def set_setting(self, key: str, value: Any) -> None:
        await self.execute(
            "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, _dumps(value), now_ts()),
        )

    # ------------------------------------------------------------------ rules
    async def save_rule(self, platform: str, version: str, checksum: str, content: dict, source: str = "builtin") -> None:
        await self.execute(
            "INSERT INTO platform_rules(platform,version,checksum,source,content_json,updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(platform) DO UPDATE SET version=excluded.version, checksum=excluded.checksum, "
            "source=excluded.source, content_json=excluded.content_json, updated_at=excluded.updated_at",
            (platform, version, checksum, source, _dumps(content), now_ts()),
        )

    async def get_rule(self, platform: str) -> dict[str, Any] | None:
        row = await self.fetchone("SELECT * FROM platform_rules WHERE platform=?", (platform,))
        if row:
            row["content"] = _loads(row.pop("content_json"), {})
        return row

    async def list_rules(self) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT platform,version,checksum,source,updated_at FROM platform_rules ORDER BY platform")
        return rows

    # ------------------------------------------------------------------ identities
    async def get_identity(self, platform: str, kind: str = "guest") -> dict[str, Any] | None:
        row = await self.fetchone("SELECT * FROM platform_identities WHERE platform=? AND kind=?", (platform, kind))
        if row:
            row["cookies"] = _loads(row.get("cookie_json"), {})
            row["device"] = _loads(row.get("device_json"), {})
        return row

    async def save_identity(
        self,
        platform: str,
        kind: str,
        cookies: dict[str, str],
        device: dict[str, Any] | None = None,
        *,
        label: str = "",
        status: str = "active",
    ) -> None:
        now = now_ts()
        old = await self.get_identity(platform, kind)
        device_json = _dumps(device if device is not None else (old or {}).get("device", {}))
        await self.execute(
            "INSERT INTO platform_identities(platform,kind,label,cookie_json,device_json,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(platform,kind) DO UPDATE SET label=excluded.label, "
            "cookie_json=excluded.cookie_json, device_json=excluded.device_json, status=excluded.status, updated_at=excluded.updated_at",
            (platform, kind, label, _dumps(cookies), device_json, status, now, now),
        )

    async def mark_identity_used(self, platform: str, kind: str, *, ok: bool, cooldown_s: float = 0.0) -> None:
        now = now_ts()
        if ok:
            await self.execute(
                "UPDATE platform_identities SET fail_count=0, cooldown_until=0, status='active', last_used_at=?, updated_at=? "
                "WHERE platform=? AND kind=?",
                (now, now, platform, kind),
            )
        else:
            await self.execute(
                "UPDATE platform_identities SET fail_count=fail_count+1, cooldown_until=?, status=?, last_used_at=?, updated_at=? "
                "WHERE platform=? AND kind=?",
                (int(time.time() + cooldown_s), "cooldown" if cooldown_s > 0 else "active", now, now, platform, kind),
            )

    async def list_identities(self) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT platform,kind,label,status,fail_count,cooldown_until,last_used_at,updated_at FROM platform_identities ORDER BY platform,kind")
        return rows

    # ------------------------------------------------------------------ authors / works
    async def upsert_author(self, platform: str, author: dict[str, Any]) -> None:
        aid = str(author.get("author_id") or author.get("sec_uid") or author.get("uid") or "")
        if not aid:
            return
        await self.execute(
            """INSERT INTO authors(platform,author_id,sec_uid,unique_id,nickname,avatar,signature,
               follower_count,following_count,work_count,live_status,live_room_key,profile_json,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(platform,author_id) DO UPDATE SET sec_uid=excluded.sec_uid, unique_id=excluded.unique_id,
               nickname=excluded.nickname, avatar=excluded.avatar, signature=excluded.signature,
               follower_count=excluded.follower_count, following_count=excluded.following_count,
               work_count=excluded.work_count, live_status=excluded.live_status, live_room_key=excluded.live_room_key,
               profile_json=excluded.profile_json, updated_at=excluded.updated_at""",
            (
                platform, aid, str(author.get("sec_uid") or ""), str(author.get("unique_id") or ""),
                str(author.get("nickname") or author.get("user_name") or ""), str(author.get("avatar") or ""),
                str(author.get("signature") or ""), int(author.get("follower_count") or 0),
                int(author.get("following_count") or 0), int(author.get("work_count") or 0),
                int(author.get("live_status") or 0), str(author.get("live_room_key") or ""),
                _dumps(author.get("profile") or {}), now_ts(),
            ),
        )

    async def upsert_work(self, work: dict[str, Any], *, source: str = "single") -> int:
        now = now_ts()
        platform = work["platform"]
        work_id = str(work["work_id"])
        media = work.get("media") or {}
        raw = work.get("raw") or {}
        await self.upsert_author(platform, {
            "author_id": work.get("author_id") or work.get("author_sec_uid") or "",
            "sec_uid": work.get("author_sec_uid") or "",
            "unique_id": work.get("author_unique_id") or "",
            "nickname": work.get("author_name") or "",
            "avatar": work.get("author_avatar") or "",
        })
        await self.execute(
            """INSERT INTO works(platform,work_id,work_type,title,desc_text,author_id,author_name,author_avatar,
               author_sec_uid,author_unique_id,cover_url,duration_ms,create_time,share_url,stats_json,media_json,
               raw_json,source,collected_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(platform,work_id) DO UPDATE SET
                 work_type=excluded.work_type, title=excluded.title, desc_text=excluded.desc_text,
                 author_id=excluded.author_id, author_name=excluded.author_name, author_avatar=excluded.author_avatar,
                 author_sec_uid=excluded.author_sec_uid, author_unique_id=excluded.author_unique_id,
                 cover_url=excluded.cover_url, duration_ms=excluded.duration_ms, create_time=excluded.create_time,
                 share_url=excluded.share_url, stats_json=excluded.stats_json, media_json=excluded.media_json,
                 raw_json=excluded.raw_json, updated_at=excluded.updated_at""",
            (
                platform, work_id, work.get("work_type") or "video", work.get("title") or (work.get("desc") or "")[:80],
                work.get("desc") or work.get("desc_text") or "", str(work.get("author_id") or ""),
                work.get("author_name") or "", work.get("author_avatar") or "", work.get("author_sec_uid") or "",
                work.get("author_unique_id") or "", work.get("cover_url") or "", int(work.get("duration_ms") or 0),
                int(work.get("create_time") or 0), work.get("share_url") or "", _dumps(work.get("stats") or {}),
                _dumps(media), _dumps(raw), source, now, now,
            ),
        )
        row = await self.fetchone("SELECT id FROM works WHERE platform=? AND work_id=?", (platform, work_id))
        return int(row["id"]) if row else 0

    def _work_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row = dict(row)
        row["stats"] = _loads(row.pop("stats_json", "{}"), {})
        row["media"] = _loads(row.pop("media_json", "{}"), {})
        row["raw"] = _loads(row.pop("raw_json", "{}"), {})
        return row

    async def get_work(self, platform: str, work_id: str) -> dict[str, Any] | None:
        return self._work_row(await self.fetchone("SELECT * FROM works WHERE platform=? AND work_id=?", (platform, str(work_id))))

    async def get_work_by_pk(self, pk: int) -> dict[str, Any] | None:
        return self._work_row(await self.fetchone("SELECT * FROM works WHERE id=?", (pk,)))

    async def list_works(
        self,
        *,
        platform: str | None = None,
        work_type: str | None = None,
        author_id: str | None = None,
        search: str | None = None,
        download_status: str | None = None,
        limit: int = 24,
        offset: int = 0,
        order: str = "updated_at DESC",
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = ["1=1"]
        params: list[Any] = []
        if platform:
            where.append("platform=?")
            params.append(platform)
        if work_type:
            where.append("work_type=?")
            params.append(work_type)
        if author_id:
            where.append("author_id=?")
            params.append(author_id)
        if download_status:
            where.append("download_status=?")
            params.append(download_status)
        if search:
            where.append("(desc_text LIKE ? OR author_name LIKE ? OR work_id LIKE ? OR title LIKE ?)")
            q = f"%{search}%"
            params += [q, q, q, q]
        clause = " AND ".join(where)
        order_sql = {
            "updated_at DESC": "updated_at DESC",
            "create_time DESC": "create_time DESC",
            "collected_at DESC": "collected_at DESC",
        }.get(order, "updated_at DESC")
        total = int(await self.scalar(f"SELECT COUNT(*) FROM works WHERE {clause}", params, 0))
        rows = await self.fetchall(
            f"SELECT * FROM works WHERE {clause} ORDER BY {order_sql}, id DESC LIMIT ? OFFSET ?",
            [*params, max(1, min(limit, 100)), max(0, offset)],
        )
        return [self._work_row(r) for r in rows if r], total

    async def update_work(self, platform: str, work_id: str, **fields: Any) -> None:
        allowed = {
            "local_dir", "download_status", "comments_status", "comments_count", "media_json",
            "stats_json", "cover_url", "updated_at", "title",
        }
        sets: list[str] = []
        params: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in {"media_json", "stats_json"}:
                v = _dumps(v)
            sets.append(f"{k}=?")
            params.append(v)
        if not sets:
            return
        if "updated_at" not in fields:
            sets.append("updated_at=?")
            params.append(now_ts())
        params += [platform, str(work_id)]
        await self.execute(f"UPDATE works SET {', '.join(sets)} WHERE platform=? AND work_id=?", params)

    async def delete_work(self, platform: str, work_id: str) -> None:
        await self.execute("DELETE FROM comments WHERE platform=? AND work_id=?", (platform, work_id))
        await self.execute("DELETE FROM works WHERE platform=? AND work_id=?", (platform, work_id))

    # ------------------------------------------------------------------ comments
    async def upsert_comments(self, platform: str, work_id: str, comments: list[dict[str, Any]]) -> int:
        if not comments:
            return 0
        now = now_ts()
        rows = []
        for c in comments:
            rows.append((
                platform, str(work_id), str(c.get("comment_id") or c.get("id") or ""),
                str(c.get("root_id") or ""), str(c.get("parent_id") or ""), int(c.get("level") or 1),
                str(c.get("user_id") or ""), str(c.get("user_name") or ""), str(c.get("user_avatar") or ""),
                str(c.get("text") or ""), _dumps(c.get("emoji") or []), str(c.get("sticker_url") or ""),
                _dumps(c.get("images") or []), int(c.get("like_count") or 0), int(c.get("reply_count") or 0),
                str(c.get("ip_label") or ""), 1 if c.get("is_author") else 0, int(c.get("create_time") or 0),
                _dumps(c.get("raw") or {}), now,
            ))
        rows = [r for r in rows if r[2]]
        if not rows:
            return 0
        async with self._write_lock:
            await self.conn.executemany(
                """INSERT INTO comments(platform,work_id,comment_id,root_id,parent_id,level,user_id,user_name,
                   user_avatar,text,emoji_json,sticker_url,images_json,like_count,reply_count,ip_label,is_author,
                   create_time,raw_json,collected_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(platform,comment_id) DO UPDATE SET work_id=excluded.work_id,
                   root_id=excluded.root_id, parent_id=excluded.parent_id,
                   level=excluded.level, user_id=excluded.user_id, user_name=excluded.user_name,
                   user_avatar=excluded.user_avatar, text=excluded.text, emoji_json=excluded.emoji_json,
                   sticker_url=excluded.sticker_url, images_json=excluded.images_json, like_count=excluded.like_count,
                   reply_count=excluded.reply_count, ip_label=excluded.ip_label, is_author=excluded.is_author,
                   create_time=excluded.create_time, raw_json=excluded.raw_json, collected_at=excluded.collected_at""",
                rows,
            )
            await self.conn.commit()
        await self.execute(
            "UPDATE works SET comments_count=(SELECT COUNT(*) FROM comments WHERE platform=? AND work_id=?), updated_at=? "
            "WHERE platform=? AND work_id=?",
            (platform, str(work_id), now, platform, str(work_id)),
        )
        return len(rows)

    def _comment_row(self, row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["emoji"] = _loads(row.pop("emoji_json", "[]"), [])
        row["images"] = _loads(row.pop("images_json", "[]"), [])
        row["raw"] = _loads(row.pop("raw_json", "{}"), {})
        row["is_author"] = bool(row.get("is_author"))
        return row

    async def list_comments(
        self,
        platform: str,
        work_id: str,
        *,
        level: int | None = None,
        root_id: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        where = ["platform=?", "work_id=?"]
        params: list[Any] = [platform, str(work_id)]
        if level is not None:
            where.append("level=?")
            params.append(level)
        if root_id is not None:
            where.append("root_id=?")
            params.append(root_id)
        rows = await self.fetchall(
            f"SELECT * FROM comments WHERE {' AND '.join(where)} ORDER BY level ASC, like_count DESC, id ASC LIMIT ? OFFSET ?",
            [*params, max(1, min(limit, 2000)), max(0, offset)],
        )
        return [self._comment_row(r) for r in rows]

    async def list_all_comments(self, platform: str, work_id: str) -> list[dict[str, Any]]:
        rows = await self.fetchall(
            "SELECT * FROM comments WHERE platform=? AND work_id=? ORDER BY level ASC, create_time ASC, id ASC",
            (platform, str(work_id)),
        )
        return [self._comment_row(r) for r in rows]

    async def comment_tree(self, platform: str, work_id: str, *, root_limit: int = 30, root_offset: int = 0, reply_limit: int = 5) -> dict[str, Any]:
        total_roots = int(await self.scalar("SELECT COUNT(*) FROM comments WHERE platform=? AND work_id=? AND level=1", (platform, str(work_id)), 0))
        total_all = int(await self.scalar("SELECT COUNT(*) FROM comments WHERE platform=? AND work_id=?", (platform, str(work_id)), 0))
        roots = await self.fetchall(
            "SELECT * FROM comments WHERE platform=? AND work_id=? AND level=1 ORDER BY like_count DESC, id ASC LIMIT ? OFFSET ?",
            (platform, str(work_id), root_limit, root_offset),
        )
        out = []
        for r in roots:
            c = self._comment_row(r)
            cid = c["comment_id"]
            replies = await self.fetchall(
                "SELECT * FROM comments WHERE platform=? AND work_id=? AND level=2 AND root_id=? ORDER BY id ASC LIMIT ?",
                (platform, str(work_id), cid, reply_limit),
            )
            c["replies"] = [self._comment_row(x) for x in replies]
            c["replies_total_collected"] = int(await self.scalar(
                "SELECT COUNT(*) FROM comments WHERE platform=? AND work_id=? AND level=2 AND root_id=?",
                (platform, str(work_id), cid), 0,
            ))
            out.append(c)
        return {"items": out, "total": total_all, "root_total": total_roots, "offset": root_offset, "limit": root_limit, "has_more": root_offset + len(out) < total_roots}

    # ------------------------------------------------------------------ tasks
    def _task_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row = dict(row)
        row["payload"] = _loads(row.pop("payload_json", "{}"), {})
        row["result"] = _loads(row.pop("result_json", "{}"), {})
        return row

    async def create_task(
        self,
        type_: str,
        title: str,
        *,
        platform: str = "",
        payload: dict[str, Any] | None = None,
        priority: int = 5,
        parent_id: int | None = None,
        max_attempts: int = 3,
        scheduled_at: int = 0,
    ) -> int:
        now = now_ts()
        return await self.execute(
            """INSERT INTO tasks(type,platform,title,status,priority,payload_json,max_attempts,parent_id,
               scheduled_at,created_at,updated_at) VALUES(?,?,?,'pending',?,?,?,?,?,?,?)""",
            (type_, platform, title[:200], priority, _dumps(payload or {}), max_attempts, parent_id, scheduled_at, now, now),
        )

    async def get_task(self, task_id: int) -> dict[str, Any] | None:
        return self._task_row(await self.fetchone("SELECT * FROM tasks WHERE id=?", (task_id,)))

    async def list_tasks(self, *, status: str | None = None, type_: str | None = None, limit: int = 50, offset: int = 0, parent_id: int | None = None) -> list[dict[str, Any]]:
        where = ["1=1"]
        params: list[Any] = []
        if status:
            if status == "active":
                where.append("status IN ('pending','running','paused')")
            elif "," in status:
                marks = ",".join("?" for _ in status.split(","))
                where.append(f"status IN ({marks})")
                params.extend(status.split(","))
            else:
                where.append("status=?")
                params.append(status)
        if type_:
            where.append("type=?")
            params.append(type_)
        if parent_id is not None:
            where.append("parent_id=?")
            params.append(parent_id)
        rows = await self.fetchall(
            f"SELECT * FROM tasks WHERE {' AND '.join(where)} ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'pending' THEN 1 WHEN 'paused' THEN 2 ELSE 3 END, priority DESC, id DESC LIMIT ? OFFSET ?",
            [*params, max(1, min(limit, 200)), max(0, offset)],
        )
        return [self._task_row(r) for r in rows if r]

    async def list_runnable_tasks(self, now: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
        now = now or now_ts()
        rows = await self.fetchall(
            "SELECT * FROM tasks WHERE status='pending' AND scheduled_at<=? ORDER BY priority DESC, id ASC LIMIT ?",
            (now, limit),
        )
        return [self._task_row(r) for r in rows if r]

    async def claim_task(self, task_id: int) -> bool:
        now = now_ts()
        count = await self.execute_rowcount(
            "UPDATE tasks SET status='running', started_at=CASE WHEN started_at=0 THEN ? ELSE started_at END, "
            "heartbeat_at=?, updated_at=? WHERE id=? AND status='pending'",
            (now, now, now, task_id),
        )
        return count > 0

    async def update_task(self, task_id: int, **fields: Any) -> None:
        allowed = {"status", "progress", "result_json", "result", "error", "attempts", "scheduled_at", "started_at", "finished_at", "heartbeat_at", "title", "priority", "payload", "payload_json"}
        sets: list[str] = []
        params: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k == "result":
                k, v = "result_json", _dumps(v)
            elif k == "payload":
                k, v = "payload_json", _dumps(v)
            sets.append(f"{k}=?")
            params.append(v)
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(now_ts())
        params.append(task_id)
        await self.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id=?", params)

    async def request_task_action(self, task_id: int, action: str) -> dict[str, Any] | None:
        task = await self.get_task(task_id)
        if not task:
            return None
        now = now_ts()
        if action == "pause" and task["status"] in {"pending", "running"}:
            await self.update_task(task_id, status="paused", updated_at=now)
        elif action == "resume" and task["status"] == "paused":
            await self.update_task(task_id, status="pending", updated_at=now, scheduled_at=0)
        elif action == "cancel" and task["status"] in {"pending", "running", "paused"}:
            await self.update_task(task_id, status="cancelled", finished_at=now, updated_at=now)
        elif action == "retry" and task["status"] in {"failed", "cancelled"}:
            await self.update_task(task_id, status="pending", error="", progress=0, attempts=0, scheduled_at=0, finished_at=0, updated_at=now)
        return await self.get_task(task_id)

    async def recover_tasks(self) -> None:
        """进程重启后：running 的下载/采集任务回到 pending；live_record 标记 interrupted 由 LiveManager 决定接管。"""
        now = now_ts()
        await self.execute(
            "UPDATE tasks SET status='pending', scheduled_at=?, updated_at=?, error='服务重启，任务自动恢复' "
            "WHERE status='running' AND type!='live_record'",
            (now, now),
        )
        await self.execute(
            "UPDATE tasks SET status='cancelled', updated_at=?, finished_at=?, error='服务重启，直播任务已中断' "
            "WHERE status='running' AND type='live_record'",
            (now, now),
        )

    async def add_task_log(self, task_id: int, message: str, *, level: str = "info", data: dict[str, Any] | None = None) -> None:
        await self.execute(
            "INSERT INTO task_logs(task_id,level,message,data_json,created_at) VALUES(?,?,?,?,?)",
            (task_id, level, message[:500], _dumps(data or {}), now_ts()),
        )

    async def list_task_logs(self, task_id: int, limit: int = 50) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT * FROM task_logs WHERE task_id=? ORDER BY id DESC LIMIT ?", (task_id, limit))
        for r in rows:
            r["data"] = _loads(r.pop("data_json", "{}"), {})
        return rows

    # ------------------------------------------------------------------ download jobs
    def _download_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row = dict(row)
        row["headers"] = _loads(row.pop("headers_json", "{}"), {})
        return row

    async def create_download(
        self,
        *,
        platform: str,
        source_url: str,
        target_path: str,
        part_path: str,
        work_id: str = "",
        comment_id: str = "",
        asset_type: str = "video",
        quality: str = "",
        label: str = "",
        task_id: int | None = None,
        priority: int = 5,
        headers: dict[str, str] | None = None,
        checksum: str = "",
        max_attempts: int = 5,
    ) -> int:
        existing = await self.fetchone(
            "SELECT * FROM download_jobs WHERE platform=? AND work_id=? AND comment_id=? AND asset_type=? AND quality=? AND target_path=? "
            "AND status IN ('pending','downloading','paused','completed') ORDER BY id DESC LIMIT 1",
            (platform, work_id, comment_id, asset_type, quality, target_path),
        )
        now = now_ts()
        if existing:
            # 已存在任务时复用；失败/取消则重置
            if existing["status"] in {"completed", "paused", "downloading"}:
                return int(existing["id"])
            await self.update_download(int(existing["id"]), status="pending", error="", target_path=target_path, source_url=source_url, updated_at=now)
            return int(existing["id"])
        return await self.execute(
            """INSERT INTO download_jobs(task_id,platform,work_id,comment_id,asset_type,quality,label,source_url,
               target_path,part_path,status,priority,headers_json,checksum,max_attempts,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?)""",
            (task_id, platform, work_id, comment_id, asset_type, quality, label, source_url, target_path, part_path, priority, _dumps(headers or {}), checksum, max_attempts, now, now),
        )

    async def get_download(self, job_id: int) -> dict[str, Any] | None:
        return self._download_row(await self.fetchone("SELECT * FROM download_jobs WHERE id=?", (job_id,)))

    async def list_downloads(self, *, task_id: int | None = None, status: str | None = None, work_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        where, params = ["1=1"], []
        if task_id is not None:
            where.append("task_id=?")
            params.append(task_id)
        if status:
            where.append("status=?")
            params.append(status)
        if work_id:
            where.append("work_id=?")
            params.append(work_id)
        rows = await self.fetchall(
            f"SELECT * FROM download_jobs WHERE {' AND '.join(where)} ORDER BY priority DESC, id ASC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        )
        return [self._download_row(r) for r in rows if r]

    async def next_download_jobs(self, limit: int = 1) -> list[dict[str, Any]]:
        rows = await self.fetchall(
            "SELECT * FROM download_jobs WHERE status='pending' ORDER BY priority DESC, id ASC LIMIT ?", (limit,)
        )
        return [self._download_row(r) for r in rows if r]

    async def claim_download(self, job_id: int) -> bool:
        now = now_ts()
        count = await self.execute_rowcount(
            "UPDATE download_jobs SET status='downloading', started_at=CASE WHEN started_at=0 THEN ? ELSE started_at END, "
            "updated_at=?, attempts=attempts+1 WHERE id=? AND status='pending'", (now, now, job_id)
        )
        return count > 0

    async def update_download(self, job_id: int, **fields: Any) -> None:
        allowed = {"status", "total_bytes", "downloaded_bytes", "etag", "last_modified", "error", "attempts", "target_path", "part_path", "source_url", "completed_at", "updated_at", "headers", "headers_json"}
        sets, params = [], []
        for k, v in fields.items():
            if k == "headers":
                k, v = "headers_json", _dumps(v)
            if k not in allowed:
                continue
            sets.append(f"{k}=?")
            params.append(v)
        if not sets:
            return
        if "updated_at" not in fields:
            sets.append("updated_at=?")
            params.append(now_ts())
        params.append(job_id)
        await self.execute(f"UPDATE download_jobs SET {', '.join(sets)} WHERE id=?", params)

    async def download_summary(self, task_id: int | None = None) -> dict[str, Any]:
        where = "WHERE task_id=?" if task_id is not None else ""
        params = (task_id,) if task_id is not None else ()
        row = await self.fetchone(
            f"SELECT COUNT(*) AS total, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS completed, "
            f"SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed, SUM(CASE WHEN status IN ('pending','downloading','paused') THEN 1 ELSE 0 END) AS active, "
            f"COALESCE(SUM(downloaded_bytes),0) AS bytes, COALESCE(SUM(total_bytes),0) AS total_bytes FROM download_jobs {where}",
            params,
        )
        return {k: int(v or 0) for k, v in (row or {}).items()}

    # ------------------------------------------------------------------ live
    async def create_live_session(self, data: dict[str, Any]) -> int:
        now = now_ts()
        cols = {
            "task_id": data.get("task_id"), "platform": data["platform"], "room_key": str(data["room_key"]),
            "room_id": str(data.get("room_id") or ""), "title": data.get("title") or "",
            "anchor_id": str(data.get("anchor_id") or ""), "anchor_name": data.get("anchor_name") or "",
            "anchor_avatar": data.get("anchor_avatar") or "", "cover_url": data.get("cover_url") or "",
            "status": data.get("status") or "starting", "quality_requested": data.get("quality_requested") or "best",
            "quality_actual": data.get("quality_actual") or "", "record_enabled": 1 if data.get("record_enabled", True) else 0,
            "danmaku_enabled": 1 if data.get("danmaku_enabled", True) else 0,
            "danmaku_categories_json": _dumps(data.get("danmaku_categories") or []),
            "danmaku_available": 1 if data.get("danmaku_available", True) else 0,
            "danmaku_note": data.get("danmaku_note") or "", "record_dir": data.get("record_dir") or "",
            "options_json": _dumps(data.get("options") or {}), "started_at": now, "updated_at": now,
            "last_heartbeat_at": now,
        }
        keys = ",".join(cols.keys())
        marks = ",".join("?" for _ in cols)
        return await self.execute(f"INSERT INTO live_sessions({keys}) VALUES({marks})", list(cols.values()))

    def _live_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row = dict(row)
        row["danmaku_categories"] = _loads(row.pop("danmaku_categories_json", "[]"), [])
        row["options"] = _loads(row.pop("options_json", "{}"), {})
        row["record_enabled"] = bool(row.get("record_enabled"))
        row["danmaku_enabled"] = bool(row.get("danmaku_enabled"))
        row["danmaku_available"] = bool(row.get("danmaku_available"))
        return row

    async def get_live_session(self, session_id: int) -> dict[str, Any] | None:
        return self._live_row(await self.fetchone("SELECT * FROM live_sessions WHERE id=?", (session_id,)))

    async def list_live_sessions(self, *, active_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        where = "WHERE status IN ('starting','live','reconnecting')" if active_only else ""
        rows = await self.fetchall(f"SELECT * FROM live_sessions {where} ORDER BY id DESC LIMIT ?", (limit,))
        return [self._live_row(r) for r in rows if r]

    async def update_live_session(self, session_id: int, **fields: Any) -> None:
        allowed = {"task_id", "room_id", "title", "anchor_id", "anchor_name", "anchor_avatar", "cover_url", "status", "quality_actual",
                   "stream_url", "record_dir", "online_count", "danmaku_count", "reconnect_count", "error", "danmaku_available",
                   "danmaku_note", "last_heartbeat_at", "ended_at", "updated_at", "danmaku_categories", "options"}
        sets, params = [], []
        for k, v in fields.items():
            if k == "danmaku_categories":
                k, v = "danmaku_categories_json", _dumps(v)
            if k == "options":
                k, v = "options_json", _dumps(v)
            if k not in allowed:
                continue
            sets.append(f"{k}=?")
            params.append(v)
        if not sets:
            return
        if "updated_at" not in fields:
            sets.append("updated_at=?")
            params.append(now_ts())
        params.append(session_id)
        await self.execute(f"UPDATE live_sessions SET {', '.join(sets)} WHERE id=?", params)

    async def add_live_segment(self, session_id: int, path: str, *, quality: str = "", size_bytes: int = 0, format_: str = "ts", sequence: int = 0, started_at: int | None = None) -> int:
        return await self.execute(
            "INSERT INTO live_segments(session_id,path,quality,format,size_bytes,sequence,started_at) VALUES(?,?,?,?,?,?,?)",
            (session_id, path, quality, format_, size_bytes, sequence, started_at or now_ts()),
        )

    async def update_live_segment(self, segment_id: int, *, size_bytes: int | None = None, ended_at: int | None = None) -> None:
        sets, params = [], []
        if size_bytes is not None:
            sets.append("size_bytes=?")
            params.append(size_bytes)
        if ended_at is not None:
            sets.append("ended_at=?")
            params.append(ended_at)
        if sets:
            params.append(segment_id)
            await self.execute(f"UPDATE live_segments SET {', '.join(sets)} WHERE id=?", params)

    async def list_live_segments(self, session_id: int) -> list[dict[str, Any]]:
        return await self.fetchall("SELECT * FROM live_segments WHERE session_id=? ORDER BY sequence ASC, id ASC", (session_id,))

    async def add_danmaku(self, session_id: int, events: list[dict[str, Any]]) -> int:
        if not events:
            return 0
        now = now_ts()
        rows = []
        for e in events:
            rows.append((
                session_id, e.get("platform") or "", str(e.get("room_id") or ""), str(e.get("event_id") or ""),
                e.get("category") or "chat", str(e.get("user_id") or ""), e.get("user_name") or "",
                e.get("text") or "", _dumps(e.get("payload") or {}), int(e.get("ts_ms") or now * 1000), now,
            ))
        async with self._write_lock:
            before = self.conn.total_changes
            await self.conn.executemany(
                "INSERT OR IGNORE INTO danmaku(session_id,platform,room_id,event_id,category,user_id,user_name,text,payload_json,ts_ms,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows,
            )
            added = self.conn.total_changes - before
            if added:
                await self.conn.execute("UPDATE live_sessions SET danmaku_count=danmaku_count+?, updated_at=? WHERE id=?", (added, now, session_id))
            await self.conn.commit()
        return added

    async def list_danmaku(self, session_id: int, *, categories: list[str] | None = None, after_id: int = 0, search: str = "", limit: int = 80) -> list[dict[str, Any]]:
        where, params = ["session_id=?", "id>?"], [session_id, after_id]
        if categories:
            where.append(f"category IN ({','.join('?' for _ in categories)})")
            params.extend(categories)
        if search:
            where.append("(text LIKE ? OR user_name LIKE ?)")
            q = f"%{search}%"
            params += [q, q]
        rows = await self.fetchall(
            f"SELECT * FROM danmaku WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        )
        for r in rows:
            r["payload"] = _loads(r.pop("payload_json", "{}"), {})
        return list(reversed(rows))

    async def danmaku_category_counts(self, session_id: int) -> dict[str, int]:
        rows = await self.fetchall("SELECT category, COUNT(*) AS n FROM danmaku WHERE session_id=? GROUP BY category", (session_id,))
        return {r["category"]: int(r["n"]) for r in rows}

    async def all_danmaku(self, session_id: int) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT * FROM danmaku WHERE session_id=? ORDER BY id ASC", (session_id,))
        for r in rows:
            r["payload"] = _loads(r.pop("payload_json", "{}"), {})
        return rows

    # ------------------------------------------------------------------ subscriptions
    def _sub_row(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row = dict(row)
        row["options"] = _loads(row.pop("options_json", "{}"), {})
        row["enabled"] = bool(row.get("enabled"))
        row.setdefault("kind", "user")
        return row

    async def create_subscription(self, *, platform: str, account_key: str, account_name: str, url: str, interval_sec: int = 900, options: dict[str, Any] | None = None, avatar: str = "", kind: str = "user") -> int:
        now = now_ts()
        existing = await self.db_subscription(platform, account_key)
        if existing:
            await self.execute(
                "UPDATE subscriptions SET kind=?, account_name=?, avatar=?, url=?, interval_sec=?, options_json=?, enabled=1, updated_at=? WHERE id=?",
                (kind, account_name, avatar, url, interval_sec, _dumps(options or {}), now, existing["id"]),
            )
            return int(existing["id"])
        return await self.execute(
            "INSERT INTO subscriptions(platform,kind,account_key,account_name,avatar,url,interval_sec,options_json,enabled,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,1,?,?)",
            (platform, kind, account_key, account_name, avatar, url, interval_sec, _dumps(options or {}), now, now),
        )

    async def db_subscription(self, platform: str, account_key: str) -> dict[str, Any] | None:
        return self._sub_row(await self.fetchone("SELECT * FROM subscriptions WHERE platform=? AND account_key=?", (platform, account_key)))

    async def get_subscription(self, sub_id: int) -> dict[str, Any] | None:
        return self._sub_row(await self.fetchone("SELECT * FROM subscriptions WHERE id=?", (sub_id,)))

    async def list_subscriptions(self) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT * FROM subscriptions ORDER BY enabled DESC, id DESC")
        return [self._sub_row(r) for r in rows if r]

    async def list_due_subscriptions(self, now: int | None = None) -> list[dict[str, Any]]:
        now = now or now_ts()
        rows = await self.fetchall(
            "SELECT * FROM subscriptions WHERE enabled=1 AND (last_checked_at=0 OR last_checked_at + interval_sec <= ?) "
            "AND last_status!='checking' ORDER BY last_checked_at ASC LIMIT 5", (now,)
        )
        return [self._sub_row(r) for r in rows if r]

    async def record_subscription_works(self, sub_id: int, platform: str, work_ids: list[str]) -> list[str]:
        """写入订阅作品关系，返回本次新发现的作品 ID。"""
        if not work_ids:
            return []
        now = now_ts()
        new_ids: list[str] = []
        async with self._write_lock:
            for wid in work_ids:
                cur = await self.conn.execute(
                    "INSERT OR IGNORE INTO subscription_works(subscription_id,platform,work_id,discovered_at) VALUES(?,?,?,?)",
                    (sub_id, platform, str(wid), now),
                )
                if cur.rowcount:
                    new_ids.append(str(wid))
            await self.conn.commit()
        return new_ids

    async def list_subscription_works(self, sub_id: int, limit: int = 50) -> list[dict[str, Any]]:
        rows = await self.fetchall(
            "SELECT sw.*, w.desc_text, w.work_type, w.cover_url, w.author_name, w.download_status, w.comments_status, w.create_time, w.stats_json "
            "FROM subscription_works sw LEFT JOIN works w ON w.platform=sw.platform AND w.work_id=sw.work_id "
            "WHERE sw.subscription_id=? ORDER BY sw.discovered_at DESC, sw.rowid DESC LIMIT ?", (sub_id, limit)
        )
        for r in rows:
            r["stats"] = _loads(r.pop("stats_json", "{}"), {})
        return rows

    async def add_monitor_event(self, sub_id: int, platform: str, kind: str, event_key: str, title: str, payload: dict[str, Any] | None = None) -> bool:
        cur = await self.execute_rowcount(
            "INSERT OR IGNORE INTO monitor_events(subscription_id,platform,kind,event_key,title,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (sub_id, platform, kind, str(event_key)[:200], str(title)[:500], _dumps(payload or {}), now_ts()),
        )
        return cur > 0

    async def list_monitor_events(self, sub_id: int, limit: int = 50) -> list[dict[str, Any]]:
        rows = await self.fetchall(
            "SELECT * FROM monitor_events WHERE subscription_id=? ORDER BY id DESC LIMIT ?", (sub_id, max(1, min(int(limit), 200)))
        )
        for r in rows:
            r["payload"] = _loads(r.pop("payload_json", "{}"), {})
        return rows

    async def recent_monitor_events(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = await self.fetchall(
            "SELECT e.*, s.account_name FROM monitor_events e LEFT JOIN subscriptions s ON s.id=e.subscription_id "
            "ORDER BY e.id DESC LIMIT ?", (max(1, min(int(limit), 100)),)
        )
        for r in rows:
            r["payload"] = _loads(r.pop("payload_json", "{}"), {})
        return rows

    async def prune_task_logs(self, days: int = 30) -> int:
        cutoff = now_ts() - max(1, int(days)) * 86400
        return await self.execute_rowcount(
            "DELETE FROM task_logs WHERE created_at < ? AND task_id IN "
            "(SELECT id FROM tasks WHERE status IN ('completed','failed','cancelled'))", (cutoff,)
        )

    async def prune_monitor_events(self, keep_per_sub: int = 200) -> int:
        keep = max(20, int(keep_per_sub))
        return await self.execute_rowcount(
            "DELETE FROM monitor_events WHERE id NOT IN ("
            "SELECT id FROM monitor_events e2 WHERE e2.subscription_id=monitor_events.subscription_id "
            "ORDER BY id DESC LIMIT ?)", (keep,)
        )

    async def prune_collect_checkpoints(self, days: int = 14) -> int:
        cutoff = now_ts() - max(1, int(days)) * 86400
        return await self.execute_rowcount("DELETE FROM collect_checkpoints WHERE updated_at < ?", (cutoff,))

    async def optimize(self) -> None:
        async with self._write_lock:
            try:
                await self.conn.execute("PRAGMA optimize")
            except Exception:
                pass
            try:
                await self.conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except Exception:
                pass
            try:
                await self.conn.commit()
            except Exception:
                pass

    # ------------------------------------------------------------------ collect checkpoints
    async def save_collect_checkpoint(self, platform: str, work_id: str, kind: str, state: dict[str, Any]) -> None:
        await self.execute(
            "INSERT INTO collect_checkpoints(platform,work_id,kind,state_json,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(platform,work_id,kind) DO UPDATE SET state_json=excluded.state_json, updated_at=excluded.updated_at",
            (platform, str(work_id), kind, _dumps(state), now_ts()),
        )

    async def get_collect_checkpoint(self, platform: str, work_id: str, kind: str) -> dict[str, Any] | None:
        row = await self.fetchone(
            "SELECT state_json, updated_at FROM collect_checkpoints WHERE platform=? AND work_id=? AND kind=?",
            (platform, str(work_id), kind),
        )
        if not row:
            return None
        state = _loads(row.get("state_json"), {})
        if not isinstance(state, dict):
            return None
        state["_updated_at"] = row.get("updated_at")
        return state

    async def delete_collect_checkpoint(self, platform: str, work_id: str, kind: str) -> None:
        await self.execute("DELETE FROM collect_checkpoints WHERE platform=? AND work_id=? AND kind=?",
                           (platform, str(work_id), kind))

    # ------------------------------------------------------------------ media / storage
    async def upsert_media_asset(self, asset: dict[str, Any]) -> None:
        await self.execute(
            """INSERT INTO media_assets(platform,work_id,comment_id,asset_type,quality,source_url,local_path,size_bytes,
               sha256,width,height,duration_ms,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(platform,work_id,comment_id,asset_type,quality,local_path) DO UPDATE SET
               source_url=excluded.source_url, size_bytes=excluded.size_bytes, sha256=excluded.sha256,
               width=excluded.width, height=excluded.height, duration_ms=excluded.duration_ms,
               status=excluded.status, created_at=excluded.created_at""",
            (asset["platform"], asset.get("work_id") or "", asset.get("comment_id") or "", asset["asset_type"],
             asset.get("quality") or "", asset.get("source_url") or "", asset.get("local_path") or "",
             int(asset.get("size_bytes") or 0), asset.get("sha256") or "", int(asset.get("width") or 0),
             int(asset.get("height") or 0), int(asset.get("duration_ms") or 0), asset.get("status") or "saved", now_ts()),
        )

    async def list_media_assets(self, platform: str, work_id: str) -> list[dict[str, Any]]:
        return await self.fetchall("SELECT * FROM media_assets WHERE platform=? AND work_id=? ORDER BY id ASC", (platform, work_id))

    async def add_risk_event(self, platform: str, kind: str, message: str, detail: dict[str, Any] | None = None) -> None:
        await self.execute("INSERT INTO risk_events(platform,kind,message,detail_json,created_at) VALUES(?,?,?,?,?)", (platform, kind, message[:300], _dumps(detail or {}), now_ts()))

    async def list_risk_events(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = await self.fetchall("SELECT * FROM risk_events ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["detail"] = _loads(r.pop("detail_json", "{}"), {})
        return rows

    async def storage_stats(self) -> dict[str, Any]:
        total = int(await self.scalar("SELECT COALESCE(SUM(size_bytes),0) FROM media_assets", default=0))
        rec = int(await self.scalar("SELECT COALESCE(SUM(size_bytes),0) FROM live_segments", default=0))
        works = int(await self.scalar("SELECT COUNT(*) FROM works", default=0))
        comments = int(await self.scalar("SELECT COUNT(*) FROM comments", default=0))
        danmaku = int(await self.scalar("SELECT COUNT(*) FROM danmaku", default=0))
        return {"media_bytes": total, "recording_bytes": rec, "works": works, "comments": comments, "danmaku": danmaku}

    async def overview(self) -> dict[str, Any]:
        now = now_ts()
        active_tasks = int(await self.scalar("SELECT COUNT(*) FROM tasks WHERE status IN ('pending','running','paused')", default=0))
        running_tasks = int(await self.scalar("SELECT COUNT(*) FROM tasks WHERE status='running'", default=0))
        failed_tasks = int(await self.scalar("SELECT COUNT(*) FROM tasks WHERE status='failed'", default=0))
        completed_tasks = int(await self.scalar("SELECT COUNT(*) FROM tasks WHERE status='completed'", default=0))
        active_live = int(await self.scalar("SELECT COUNT(*) FROM live_sessions WHERE status IN ('starting','live','reconnecting')", default=0))
        subs = int(await self.scalar("SELECT COUNT(*) FROM subscriptions WHERE enabled=1", default=0))
        today = int(await self.scalar("SELECT COUNT(*) FROM works WHERE collected_at>=?", (now - 86400,), 0))
        downloads = await self.download_summary()
        storage = await self.storage_stats()
        platforms = await self.fetchall("SELECT platform, COUNT(*) AS works, COALESCE(SUM(comments_count),0) AS comments FROM works GROUP BY platform")
        return {
            "active_tasks": active_tasks, "running_tasks": running_tasks, "failed_tasks": failed_tasks,
            "completed_tasks": completed_tasks, "active_live": active_live, "subscriptions": subs,
            "works_today": today, "downloads": downloads, "storage": storage, "platforms": platforms,
        }