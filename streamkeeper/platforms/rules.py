"""声明式平台规则：内置 JSON → SQLite 热更新覆盖 → 可选远端同步。

规则只描述“容易变化的平台事实”（端点、选择器、错误码、限额、画质顺序），
签名和解析代码保持独立。动态更新后通过回调热重建适配器。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import httpx

from streamkeeper.core.errors import StreamKeeperError

RULES_DIR = Path(__file__).with_name("rules")
REQUIRED_KEYS = {"platform", "version", "endpoints", "limits", "capabilities"}


def _canonical(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def checksum(data: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(data).encode("utf-8")).hexdigest()


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def validate_rule(data: dict[str, Any]) -> None:
    if not isinstance(data, dict):
        raise StreamKeeperError("规则必须是 JSON 对象")
    missing = REQUIRED_KEYS - set(data.keys())
    if missing:
        raise StreamKeeperError(f"规则缺少字段：{', '.join(sorted(missing))}")
    if not isinstance(data["endpoints"], dict) or not isinstance(data["limits"], dict) or not isinstance(data["capabilities"], dict):
        raise StreamKeeperError("endpoints / limits / capabilities 必须是对象")
    if not isinstance(data["version"], str) or not data["version"].strip():
        raise StreamKeeperError("version 必须是非空字符串")


class RuleStore:
    def __init__(self, db: Any, *, rules_dir: Path | None = None, bus: Any = None):
        self.db = db
        self.rules_dir = rules_dir or RULES_DIR
        self.bus = bus
        self._cache: dict[str, dict[str, Any]] = {}
        self._on_change: list[Callable[[str, dict[str, Any]], None]] = []

    def on_change(self, cb: Callable[[str, dict[str, Any]], None]) -> None:
        self._on_change.append(cb)

    def builtin_platforms(self) -> list[str]:
        return sorted(p.stem for p in self.rules_dir.glob("*.json"))

    async def init(self) -> None:
        for platform in self.builtin_platforms():
            builtin = self._read_file(self.rules_dir / f"{platform}.json")
            stored = await self.db.get_rule(platform)
            data = builtin
            source = "builtin"
            if stored and stored.get("source") != "builtin" and stored.get("content"):
                # 用户热更新过的规则优先，但补齐内置新增的顶层键
                data = deep_merge(builtin, stored["content"])
                source = stored.get("source") or "override"
            self._cache[platform] = data
            await self.db.save_rule(platform, data["version"], checksum(data), data, source=source)

    def _read_file(self, path: Path) -> dict[str, Any]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise StreamKeeperError(f"读取规则失败 {path.name}: {exc}") from exc
        validate_rule(data)
        return data

    def get(self, platform: str) -> dict[str, Any]:
        if platform not in self._cache:
            raise StreamKeeperError(f"平台规则不存在：{platform}", code="RULE_NOT_FOUND", http_status=404)
        return self._cache[platform]

    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self._cache)

    async def summary(self) -> list[dict[str, Any]]:
        out = []
        for platform, data in sorted(self._cache.items()):
            row = await self.db.get_rule(platform) or {}
            out.append({
                "platform": platform, "name": data.get("name") or platform, "version": data.get("version"),
                "checksum": checksum(data)[:12], "source": row.get("source") or "builtin",
                "updated_at": row.get("updated_at") or 0, "enabled": bool(data.get("enabled", True)),
                "capabilities": data.get("capabilities") or {}, "notes": data.get("notes") or "",
            })
        return out

    async def apply(self, platform: str, patch_or_full: dict[str, Any], *, replace: bool = False, source: str = "api") -> dict[str, Any]:
        old = self.get(platform)
        candidate = dict(patch_or_full) if replace else deep_merge(old, patch_or_full)
        candidate["platform"] = platform
        validate_rule(candidate)
        new_cs = checksum(candidate)
        if new_cs == checksum(old):
            return {"changed": False, "platform": platform, "version": old["version"], "checksum": new_cs[:12]}
        self._cache[platform] = candidate
        await self.db.save_rule(platform, candidate["version"], new_cs, candidate, source=source)
        for cb in self._on_change:
            try:
                cb(platform, candidate)
            except Exception:
                pass
        if self.bus:
            self.bus.publish("rule.updated", platform=platform, version=candidate["version"])
        return {"changed": True, "platform": platform, "version": candidate["version"], "checksum": new_cs[:12]}

    async def reload_builtin(self, platform: str) -> dict[str, Any]:
        path = self.rules_dir / f"{platform}.json"
        if not path.exists():
            raise StreamKeeperError(f"没有内置规则文件：{platform}", code="RULE_NOT_FOUND", http_status=404)
        data = self._read_file(path)
        self._cache[platform] = data
        await self.db.save_rule(platform, data["version"], checksum(data), data, source="builtin")
        for cb in self._on_change:
            try:
                cb(platform, data)
            except Exception:
                pass
        if self.bus:
            self.bus.publish("rule.updated", platform=platform, version=data["version"])
        return {"changed": True, "platform": platform, "version": data["version"], "checksum": checksum(data)[:12]}

    async def sync_remote(self, url: str) -> dict[str, Any]:
        """从自建规则仓库拉取 {platform: rule} 或单平台规则并逐个应用。"""
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                res = await client.get(url)
                res.raise_for_status()
                payload = res.json()
        except Exception as exc:
            raise StreamKeeperError(f"拉取远端规则失败：{exc}", code="RULE_SYNC_FAILED", http_status=502) from exc
        applied = []
        if isinstance(payload, dict) and "platform" in payload:
            r = await self.apply(payload["platform"], payload, replace=True, source=f"remote:{url[:120]}")
            applied.append(r)
        elif isinstance(payload, dict) and isinstance(payload.get("rules"), dict):
            payload = payload["rules"]
            for platform, rule in payload.items():
                if platform in self._cache:
                    applied.append(await self.apply(platform, rule, replace=True, source=f"remote:{url[:120]}"))
        elif isinstance(payload, dict):
            for platform, rule in payload.items():
                if isinstance(rule, dict) and platform in self._cache:
                    applied.append(await self.apply(platform, rule, replace=True, source=f"remote:{url[:120]}"))
        else:
            raise StreamKeeperError("远端规则格式无法识别")
        return {"applied": applied}