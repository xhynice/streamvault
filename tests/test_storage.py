from __future__ import annotations

from types import SimpleNamespace

import pytest

from streamkeeper.core.errors import PlatformError
from streamkeeper.core.rate_limit import EventBus
from streamkeeper.services.storage import StorageService


class FakeApi:
    def __init__(self, fail_upload=False):
        self.fail_upload = fail_upload
        self.uploads = []
        self.downloads = []
        self.remote = {"media/a.mp4": b"remote-bytes"}

    def batch_bucket_files(self, bucket, add=None, token=None):
        if self.fail_upload:
            raise RuntimeError("mock upload denied")
        self.uploads.append((bucket, list(add or []), token))

    def list_bucket_tree(self, bucket, prefix=None, recursive=True, token=None):
        return [{"path": p, "type": "file", "size": len(v)} for p, v in self.remote.items() if not prefix or p.startswith(prefix)]

    def download_bucket_files(self, bucket, files=None, token=None):
        for remote, dest in files or []:
            self.downloads.append((bucket, remote, dest))
            open(dest, "wb").write(self.remote[remote])


async def test_storage_configuration_urls_and_mock_upload(db, settings, tmp_path, monkeypatch):
    bus = EventBus()
    service = StorageService(SimpleNamespace(settings=settings, db=db, bus=bus))
    assert service.configured() is False and service.public_url("a/b.mp4") == ""
    st = await service.status()
    assert st["configured"] is False and st["objects"]["total"] == 0
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"123456")
    with pytest.raises(PlatformError) as ei:
        await service.upload_file(sample)
    assert ei.value.code == "HF_NOT_CONFIGURED"

    settings.hf_bucket = "demo/bucket"
    settings.hf_token = "hf_mock_token"
    settings.hf_auto_sync = True
    assert service.writable() is True
    assert service.public_url("media/a b.mp4") == "https://huggingface.co/buckets/demo/bucket/resolve/media/a%20b.mp4"
    st = await service.status()
    assert st["configured"] is True and st["writable"] is True and st["public_url_template"].endswith("/resolve/{path}")

    fake = FakeApi()
    monkeypatch.setattr(service, "_api", lambda token=None: fake)
    events = []
    bus.subscribe()
    res = await service.upload_file(sample, remote_path="media/sample.bin")
    assert res["remote_path"] == "media/sample.bin" and res["url"].endswith("/media/sample.bin")
    assert fake.uploads and fake.uploads[0][0] == "demo/bucket" and fake.uploads[0][2] == "hf_mock_token"
    rows = await service.list_objects()
    assert len(rows) == 1 and rows[0]["status"] == "synced" and rows[0]["size_bytes"] == 6

    tree = await service.remote_tree("media/")
    assert tree and tree[0]["path"] == "media/a.mp4"
    fake.remote["rel.txt"] = b"hello"
    dl = await service.download_file("rel.txt", tmp_path / "restored.txt")
    assert dl["exists"] is True and dl["size_bytes"] == 5 and (tmp_path / "restored.txt").read_bytes() == b"hello"

    failed_service = StorageService(SimpleNamespace(settings=settings, db=db, bus=bus))
    monkeypatch.setattr(failed_service, "_api", lambda token=None: FakeApi(fail_upload=True))
    with pytest.raises(PlatformError) as ei2:
        await failed_service.upload_file(sample, remote_path="media/fail.bin")
    assert ei2.value.code == "HF_UPLOAD_FAILED"
    row = await db.fetchone("SELECT * FROM storage_objects WHERE remote_path='media/fail.bin'")
    assert row["status"] == "error" and "mock upload denied" in row["error"]
