"""Hugging Face Bucket 适配：上传、公共读取地址、远程清单与全量同步。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import quote

from streamkeeper.core.errors import PlatformError
from streamkeeper.db.database import now_ts

logger = logging.getLogger(__name__)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class StorageService:
    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.settings = runtime.settings
        self.db = runtime.db
        self.bus = runtime.bus

    @property
    def bucket(self) -> str:
        return (getattr(self.settings, "hf_bucket", None) or "").strip().strip("/")

    @property
    def token(self) -> str:
        return (getattr(self.settings, "hf_token", None) or "").strip()

    def configured(self) -> bool:
        return bool(self.bucket)

    def writable(self) -> bool:
        return bool(self.bucket and self.token)

    def public_url(self, remote_path: str) -> str:
        if not self.bucket:
            return ""
        if getattr(self.settings, "hf_public_base_url", None):
            return f"{self.settings.hf_public_base_url.rstrip('/')}/{quote(remote_path.lstrip('/'))}"
        return f"https://huggingface.co/buckets/{self.bucket}/resolve/{quote(remote_path.lstrip('/'))}"

    def relative_path(self, local_path: Path) -> str:
        data_dir = Path(self.settings.data_dir).resolve()
        try:
            rel = local_path.resolve().relative_to(data_dir)
            return rel.as_posix()
        except Exception:
            return f"misc/{local_path.name}"

    def _api(self, token: str | bool | None = None) -> Any:
        try:
            from huggingface_hub import HfApi
        except Exception as exc:
            raise PlatformError("未安装 huggingface_hub，请 pip install huggingface_hub", code="HF_NOT_AVAILABLE") from exc
        return HfApi(token=token if token is not None else (self.token or None))

    async def status(self) -> dict[str, Any]:
        row = await self.db.fetchone(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN status='synced' THEN 1 ELSE 0 END) AS synced, "
            "SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS failed, COALESCE(SUM(size_bytes),0) AS bytes FROM storage_objects"
        ) or {}
        return {
            "configured": self.configured(), "writable": self.writable(), "token_set": bool(self.token),
            "bucket": self.bucket, "auto_sync": bool(getattr(self.settings, "hf_auto_sync", False)),
            "public_url_template": (f"https://huggingface.co/buckets/{self.bucket}/resolve/{{path}}" if self.bucket else ""),
            "objects": {k: int(v or 0) for k, v in row.items()},
        }

    async def bucket_info(self) -> dict[str, Any]:
        if not self.bucket:
            raise PlatformError("尚未配置 Hugging Face Bucket（STREAMKEEPER_HF_BUCKET）", code="HF_NOT_CONFIGURED")
        def _run() -> Any:
            api = self._api(self.token or True)
            info = api.bucket_info(self.bucket, token=self.token or True)
            return info
        try:
            info = await asyncio.to_thread(_run)
        except Exception as exc:
            raise PlatformError(f"读取 Hugging Face Bucket 信息失败：{exc}", code="HF_ERROR") from exc
        def _as_dict(obj: Any) -> dict[str, Any]:
            if isinstance(obj, dict):
                return obj
            for attr in ("__dict__", "to_dict"):
                if attr == "to_dict" and hasattr(obj, attr):
                    try:
                        return obj.to_dict()
                    except Exception:
                        pass
            return {k: str(v) for k, v in vars(obj).items() if not k.startswith("_")} if hasattr(obj, "__dict__") else {"value": str(obj)}
        data = _as_dict(info)
        return {k: (v if isinstance(v, (str, int, float, bool, type(None))) else str(v)) for k, v in data.items()}

    async def upload_file(self, local_path: str | Path, remote_path: str | None = None, *, token: str | None = None,
                          bucket: str | None = None) -> dict[str, Any]:
        path = Path(local_path)
        if not path.exists() or not path.is_file():
            raise PlatformError(f"本地文件不存在：{path}", code="FILE_NOT_FOUND")
        b = (bucket or self.bucket).strip("/")
        if not b:
            raise PlatformError("尚未配置 Hugging Face Bucket", code="HF_NOT_CONFIGURED")
        tok = token if token is not None else self.token
        if not tok:
            raise PlatformError("上传需要 STREAMKEEPER_HF_TOKEN（Hugging Face 写权限令牌）", code="HF_TOKEN_REQUIRED")
        remote = (remote_path or self.relative_path(path)).lstrip("/")
        size = path.stat().st_size
        sha = await asyncio.to_thread(_sha256, path)
        created = now_ts()
        await self.db.execute(
            """INSERT INTO storage_objects(local_path,remote_bucket,remote_path,size_bytes,sha256,status,error,created_at)
               VALUES(?,?,?,?,?,'uploading','',?)
               ON CONFLICT(remote_bucket,remote_path) DO UPDATE SET local_path=excluded.local_path, size_bytes=excluded.size_bytes,
               sha256=excluded.sha256, status='uploading', error='', created_at=excluded.created_at""",
            (str(path), b, remote, size, sha, created),
        )
        try:
            def _run() -> Any:
                api = self._api(tok)
                api.batch_bucket_files(b, add=[(str(path), remote)], token=tok)
                return True
            await asyncio.to_thread(_run)
        except Exception as exc:
            await self.db.execute(
                "UPDATE storage_objects SET status='error', error=? WHERE remote_bucket=? AND remote_path=?",
                (str(exc)[:500], b, remote),
            )
            raise PlatformError(f"上传到 Hugging Face Bucket 失败：{exc}", code="HF_UPLOAD_FAILED") from exc
        await self.db.execute(
            "UPDATE storage_objects SET status='synced', error='', size_bytes=?, sha256=?, last_synced_at=? WHERE remote_bucket=? AND remote_path=?",
            (size, sha, now_ts(), b, remote),
        )
        result = {"local_path": str(path), "bucket": b, "remote_path": remote, "size_bytes": size, "sha256": sha,
                  "url": self.public_url(remote) if b == self.bucket else f"https://huggingface.co/buckets/{b}/resolve/{quote(remote)}"}
        self.bus.publish("storage.synced", **result)
        return result

    async def sync_paths(self, paths: list[str | Path], *, task_id: int | None = None) -> dict[str, Any]:
        results, errors = [], []
        for idx, p in enumerate(paths):
            try:
                res = await self.upload_file(p)
                results.append(res)
                if task_id:
                    await self.db.add_task_log(task_id, f"已同步：{res['remote_path']}（{res['size_bytes']} 字节）")
            except Exception as exc:
                errors.append({"path": str(p), "error": str(exc)[:300]})
                if task_id:
                    await self.db.add_task_log(task_id, f"同步失败：{p}：{exc}", level="warn")
            if task_id:
                await self.db.update_task(task_id, progress=round((idx + 1) / max(1, len(paths)) * 95, 1), heartbeat_at=now_ts())
        return {"total": len(paths), "synced": len(results), "failed": len(errors), "results": results, "errors": errors}

    async def _candidate_files(self) -> list[Path]:
        files: list[Path] = []
        # 已完成下载的媒体
        seen: set[str] = set()
        rows2 = await self.db.fetchall("SELECT target_path FROM download_jobs WHERE status='completed'")
        for r in rows2:
            p = Path(r["target_path"])
            if p.exists() and p.is_file() and str(p) not in seen:
                seen.add(str(p)); files.append(p)
        segs = await self.db.fetchall("SELECT path FROM live_segments")
        for s in segs:
            p = Path(s["path"])
            if p.exists() and p.is_file() and str(p) not in seen:
                seen.add(str(p)); files.append(p)
        meta = Path(self.settings.metadata_dir)
        if meta.exists():
            for p in meta.rglob("*.json"):
                if p.is_file() and str(p) not in seen:
                    seen.add(str(p)); files.append(p)
        return files

    async def sync_all(self, *, task_id: int | None = None, only_missing: bool = True) -> dict[str, Any]:
        if not self.writable():
            raise PlatformError("同步到 Hugging Face Bucket 需要配置 STREAMKEEPER_HF_BUCKET 与 STREAMKEEPER_HF_TOKEN", code="HF_NOT_CONFIGURED")
        files = await self._candidate_files()
        if only_missing:
            rows = await self.db.fetchall("SELECT remote_path FROM storage_objects WHERE status='synced' AND remote_bucket=?", (self.bucket,))
            synced = {r["remote_path"] for r in rows}
            files = [p for p in files if self.relative_path(p) not in synced]
        if task_id:
            await self.db.add_task_log(task_id, f"待同步文件 {len(files)} 个 → {self.bucket}")
        return await self.sync_paths(files, task_id=task_id)

    async def run_task(self, task: dict[str, Any]) -> dict[str, Any]:
        payload = task.get("payload") or {}
        task_id = int(task["id"])
        paths = payload.get("paths")
        if paths:
            return await self.sync_paths(list(paths), task_id=task_id)
        return await self.sync_all(task_id=task_id, only_missing=bool(payload.get("only_missing", True)))

    async def list_objects(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self.db.fetchall("SELECT * FROM storage_objects ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),))
        for r in rows:
            r["url"] = self.public_url(r["remote_path"]) if r.get("remote_bucket") == self.bucket else ""
        return rows

    async def remote_tree(self, prefix: str = "") -> list[dict[str, Any]]:
        if not self.bucket:
            raise PlatformError("尚未配置 Hugging Face Bucket", code="HF_NOT_CONFIGURED")
        def _run() -> list[dict[str, Any]]:
            api = self._api(self.token or True)
            items = list(api.list_bucket_tree(self.bucket, prefix=prefix or None, recursive=True, token=self.token or True))
            out = []
            for it in items:
                if isinstance(it, dict):
                    out.append(it)
                else:
                    out.append({"path": getattr(it, "path", str(it)), "type": getattr(it, "type", "file"),
                                "size": getattr(it, "size", 0)})
            return out
        try:
            return await asyncio.to_thread(_run)
        except Exception as exc:
            raise PlatformError(f"读取 Bucket 文件清单失败：{exc}", code="HF_ERROR") from exc

    async def download_file(self, remote_path: str, local_path: str | Path | None = None) -> dict[str, Any]:
        if not self.bucket:
            raise PlatformError("尚未配置 Hugging Face Bucket", code="HF_NOT_CONFIGURED")
        rel = remote_path.lstrip("/")
        dest = Path(local_path) if local_path else (Path(self.settings.data_dir) / "restored" / rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        def _run() -> Any:
            api = self._api(self.token or True)
            api.download_bucket_files(self.bucket, files=[(rel, str(dest))], token=self.token or True)
            return True
        try:
            await asyncio.to_thread(_run)
        except Exception as exc:
            raise PlatformError(f"从 Bucket 下载失败：{exc}", code="HF_DOWNLOAD_FAILED") from exc
        return {"remote_path": rel, "local_path": str(dest), "exists": dest.exists(), "size_bytes": dest.stat().st_size if dest.exists() else 0}

    async def auto_sync_completed(self, event: dict[str, Any]) -> None:
        if not (getattr(self.settings, "hf_auto_sync", False) and self.writable()):
            return
        local_path = event.get("local_path") or event.get("path")
        if not local_path:
            return
        try:
            await self.upload_file(local_path)
        except Exception as exc:
            logger.warning("自动同步到 HF Bucket 失败：%s", exc)