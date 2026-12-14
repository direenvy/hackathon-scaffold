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

# No test may reach a real provider. Clearing every key means the suite runs
# the stub, costs nothing, needs no network, and gives the same result on a
# machine that happens to have a key exported.
for _var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER", "LLM_MODEL",
             "LLM_FALLBACK_MODELS", "LLM_TIMEOUT_SECONDS"):
    os.environ.pop(_var, None)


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
