#!/usr/bin/env python3
"""检查 StreamVault 运行依赖与数据目录；退出码非 0 表示存在阻塞项。"""
from __future__ import annotations

import importlib.util
import json
import shutil
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamkeeper.config import Settings  # noqa: E402

CHROMIUM_CANDIDATES = [
    "/usr/local/bin/chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
]


def main() -> int:
    settings = Settings()
    report: dict = {"python": sys.version.split()[0], "ok": True, "blocking": [], "warnings": []}
    if sys.version_info < (3, 11):
        report["blocking"].append("Python 需要 >= 3.11")
    for binary in ("ffmpeg", settings.ffmpeg_bin, settings.ffprobe_bin):
        path = shutil.which(binary)
        key = f"binary:{binary}"
        report[key] = path or ""
        if not path:
            if binary == "ffmpeg" or binary == settings.ffmpeg_bin:
                report["blocking"].append(f"未找到 {binary}（直播录制必需）")
            else:
                report["warnings"].append(f"未找到 {binary}（片段时长探测可能受限）")
    chrome = next((p for p in CHROMIUM_CANDIDATES if Path(p).exists()), "") or shutil.which("chromium") or shutil.which("google-chrome") or ""
    report["chromium"] = chrome
    report["playwright_module"] = importlib.util.find_spec("playwright") is not None
    if not chrome and not report["playwright_module"]:
        report["warnings"].append("未检测到 Chromium/Playwright：抖音游客引导可能失败，可执行 python -m playwright install chromium")
    report["data_dir"] = str(Path(settings.data_dir).resolve())
    try:
        settings.ensure_dirs()
        probe = settings.temp_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        report["data_dir_writable"] = True
    except Exception as exc:
        report["data_dir_writable"] = False
        report["blocking"].append(f"数据目录不可写：{exc}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        report["port_free"] = s.connect_ex(("127.0.0.1", int(settings.port))) != 0
        report["port"] = int(settings.port)
    if not report["port_free"]:
        report["warnings"].append(f"端口 {settings.port} 已被占用（可能已有 StreamVault 实例运行）")
    if report["blocking"]:
        report["ok"] = False
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
