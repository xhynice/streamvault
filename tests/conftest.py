from __future__ import annotations

import pytest
import pytest_asyncio

from streamkeeper.config import Settings
from streamkeeper.db.database import Database


@pytest_asyncio.fixture
async def db(tmp_path):
    database = Database(tmp_path / "test.db")
    await database.init()
    yield database
    await database.close()


@pytest.fixture
def settings(tmp_path):
    s = Settings(data_dir=tmp_path / "data", hf_token=None, hf_bucket=None, hf_auto_sync=False)
    s.ensure_dirs()
    return s
