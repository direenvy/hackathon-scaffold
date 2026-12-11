"""Every test gets a throwaway database and the stub model.

`DB_PATH` is read at import time in `app.db`, so it has to be set before the
module is imported — hence the environment variable here rather than a fixture
that patches it afterwards.
"""

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="triage-tests-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ.pop("ANTHROPIC_API_KEY", None)


@pytest.fixture(autouse=True)
def fresh_db():
    """A clean database per test, so no test can depend on another's rows."""
    from app import db

    path = Path(db.DB_PATH)
    if path.exists():
        path.unlink()
    db.init_db()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
