import itertools
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Configure before importing the app (settings/engine are created at import time).
_TMP = Path(tempfile.mkdtemp(prefix="twiggy_test_"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("AUTO_SEED", "true")
os.environ.setdefault("SIMULATOR_STAGE_SECONDS", "45")
os.environ.setdefault("LLM_API_KEY", "")

import httpx  # noqa: E402
import pytest  # noqa: E402
import uvicorn  # noqa: E402

from app.main import app  # noqa: E402


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def live_server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            if httpx.get(base + "/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:  # pragma: no cover
        raise RuntimeError("live server did not start")
    yield base
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
def client(live_server):
    with httpx.Client(base_url=live_server, timeout=30) as c:
        yield c


@pytest.fixture(scope="session")
def eval_token(client):
    counter = itertools.count(1)

    def _make(**profile):
        body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}
        body.update(profile)
        r = client.post("/api/eval/token", json=body)
        assert r.status_code == 200, r.text
        return r.json()["token"]

    return _make


@pytest.fixture(scope="session")
def unique_email():
    counter = itertools.count(1)

    def _make(prefix: str = "user") -> str:
        return f"{prefix}{next(counter)}@test.twiggy"

    return _make
