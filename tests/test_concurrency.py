"""The browser fires /status and a view's first request together, so the
first requests after a server start run in parallel. They must all succeed.

A true cold start needs a fresh process (Chroma keeps process-wide state), so
each attempt runs in a subprocess against an index built beforehand.
"""

import os
import subprocess
import sys
from pathlib import Path

from conftest import CODES, TEST_MEMBER

REPO_ROOT = Path(__file__).resolve().parent.parent

COLD_START = """
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.main import app

with TestClient(app) as client:
    # Content routes need a session. Joining touches only the state DB, so
    # the parallel requests below still race on Chroma's cold start.
    joined = client.post("/join", json={"code": CODE})
    assert joined.status_code == 200, joined.text
    paths = ["/graph", "/chunks", "/status"] * 4
    with ThreadPoolExecutor(max_workers=len(paths)) as pool:
        codes = list(pool.map(lambda p: client.get(p).status_code, paths))
print(codes)
assert codes == [200] * len(paths), codes
"""


def test_parallel_first_requests_after_a_cold_start_all_succeed(ingested_env):
    env = {**os.environ, "PYTHONWARNINGS": "ignore"}
    script = f"CODE = {CODES[TEST_MEMBER]!r}\n" + COLD_START

    for attempt in range(5):
        run = subprocess.run(
            [sys.executable, "-c", script],
            cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120,
        )
        assert run.returncode == 0, f"attempt {attempt}: {run.stdout[-300:]} {run.stderr[-600:]}"
