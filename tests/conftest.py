import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="snapgrade-tests-"))
os.environ["SNAPGRADE_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["SNAPGRADE_STORAGE_DIR"] = str(_tmp / "storage")
os.environ["SNAPGRADE_REDIS_URL"] = ""
os.environ["SNAPGRADE_SECRET_KEY"] = "test-secret-key-that-is-at-least-32-bytes"
os.environ["SNAPGRADE_SCAN_DPI"] = "150"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as c:
        yield c
