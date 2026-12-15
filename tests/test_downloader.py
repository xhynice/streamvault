from __future__ import annotations

import asyncio
import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from streamkeeper.core.rate_limit import EventBus
from streamkeeper.services.downloader import ResumableDownloader, _parse_content_range

PAYLOAD = (b"StreamVault-resume-test-" * 40000)[: 2 * 1024 * 1024 + 12345]
RANGE_LOG: list[str] = []


class RangeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path == "/missing.mp4":
            self.send_response(404); self.send_header("content-length", "0"); self.end_headers(); return
        start = 0
        rng = self.headers.get("range")
        RANGE_LOG.append(rng or "")
        if rng and rng.startswith("bytes="):
            start = int(rng.split("=", 1)[1].split("-", 1)[0])
            if start >= len(PAYLOAD):
                self.send_response(416)
                self.send_header("content-range", f"bytes */{len(PAYLOAD)}")
                self.send_header("content-length", "0"); self.end_headers(); return
            self.send_response(206)
            self.send_header("content-range", f"bytes {start}-{len(PAYLOAD)-1}/{len(PAYLOAD)}")
        else:
            self.send_response(200)
        body = PAYLOAD[start:]
        self.send_header("content-length", str(len(body)))
        self.send_header("accept-ranges", "bytes")
        self.send_header("etag", '"sv-etag-1"')
        self.end_headers()
        try:
            for i in range(0, len(body), 32768):
                self.wfile.write(body[i:i + 32768])
                self.wfile.flush()
                time.sleep(0.025)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        return


def test_parse_content_range():
    assert _parse_content_range("bytes 100-199/1000") == (100, 199, 1000)
    assert _parse_content_range("bytes */1000") == (0, 0, 1000)
    assert _parse_content_range(None) == (0, 0, 0)
    assert _parse_content_range("garbage") == (0, 0, 0)


async def _wait_status(downloader, jid, wanted: set[str], timeout=15.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        job = await downloader.db.get_download(jid)
        last = job
        if job and job["status"] in wanted:
            return job
        await asyncio.sleep(0.08)
    raise AssertionError(f"download job {jid} stuck in {last and last['status']}")


async def test_pause_resume_range_and_retry_failed(db, settings, tmp_path):
    settings.download_concurrency = 1
    server = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    downloader = ResumableDownloader(settings=settings, db=db, bus=EventBus())
    await downloader.start()
    try:
        target = tmp_path / "out" / "video.mp4"
        jid = await downloader.enqueue(platform="douyin", source_url=f"{base}/video.mp4", target_path=str(target),
                                       work_id="w1", asset_type="video")
        # 等待下载到一部分后暂停
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = await db.get_download(jid)
            if job and int(job["downloaded_bytes"] or 0) > 200_000:
                break
            await asyncio.sleep(0.05)
        await downloader.pause_job(jid)
        paused = await _wait_status(downloader, jid, {"paused"})
        # 状态先置为 paused，流式任务最迟在下一次 0.6s 状态检查时停止落盘
        await asyncio.sleep(0.85)
        part = Path(paused["part_path"])
        paused_size = part.stat().st_size
        assert paused["status"] == "paused" and 0 < paused_size < len(PAYLOAD)
        assert not target.exists()

        await downloader.resume_job(jid)
        done = await _wait_status(downloader, jid, {"completed", "failed"}, timeout=25)
        assert done["status"] == "completed" and done["downloaded_bytes"] == len(PAYLOAD)
        assert target.exists() and target.stat().st_size == len(PAYLOAD)
        assert hashlib.sha256(target.read_bytes()).hexdigest() == hashlib.sha256(PAYLOAD).hexdigest()
        assert not part.exists()
        assert any(r.startswith(f"bytes={paused_size}-") for r in RANGE_LOG), (paused_size, RANGE_LOG)
        asset = await db.fetchone("SELECT * FROM media_assets WHERE work_id='w1'")
        assert asset["status"] == "saved" and asset["size_bytes"] == len(PAYLOAD)

        # 404 不重试，直接 failed；retry 入口能把 failed 任务重新排队
        bad_target = tmp_path / "out" / "missing.mp4"
        bad_id = await downloader.enqueue(platform="douyin", source_url=f"{base}/missing.mp4",
                                          target_path=str(bad_target), asset_type="video", max_attempts=3)
        failed = await _wait_status(downloader, bad_id, {"failed", "completed"})
        assert failed["status"] == "failed" and "404" in failed["error"]
        await downloader.resume_job(bad_id)
        refreshed = await db.get_download(bad_id)
        assert refreshed["attempts"] == 0 and refreshed["status"] != "failed"
    finally:
        await downloader.close()
        server.shutdown()
